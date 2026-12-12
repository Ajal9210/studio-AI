"""Phase 6 atomic checkpoint persistence and idempotent job recovery."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wedding_editor.analysis.text_engine import SupportedLanguage
from wedding_editor.automation import run_auto_pipeline
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy

from .contracts import JobCheckpoint, JobState, StageResult, StageStatus
from .registry import ModuleRegistry
from .state_machine import assert_transition


def save_checkpoint(checkpoint_path: Path, checkpoint: JobCheckpoint) -> Path:
    """Atomically write a JobCheckpoint JSON without touching source folders."""
    resolved = checkpoint_path.resolve()
    tmp_path = resolved.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(checkpoint.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(resolved)
    return resolved


def load_checkpoint(checkpoint_path: Path) -> JobCheckpoint:
    """Load and strictly validate a saved JobCheckpoint JSON."""
    raw = checkpoint_path.read_text(encoding="utf-8")
    return JobCheckpoint.model_validate_json(raw)


def _advance_from_recovery(current_state: JobState, target: JobState) -> JobState:
    """Transition safely from interrupted or recovering state toward target."""
    if current_state == JobState.COMPLETED:
        return JobState.COMPLETED
    if current_state in {JobState.FAILED, JobState.CANCELLED}:
        raise MediaError(
            f"Terminal holatdagi ({current_state.value}) ishni davom ettirib bo'lmaydi."
        )
    if current_state in {JobState.RECOVERING, JobState.WAITING_FOR_USER}:
        assert_transition(current_state, target)
        return target
    if current_state == JobState.CREATED:
        assert_transition(current_state, JobState.PREFLIGHT)
        return _advance_from_recovery(JobState.PREFLIGHT, target)
    return target


def resume_orchestrated_auto(
    checkpoint_path: Path,
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    registry: ModuleRegistry,
    sequence_name: str = "AI Editor Auto Edit",
    limit: int | None = None,
    render_preset_id: str = "h264_delivery",
    subtitle_language: SupportedLanguage = "uz",
    transcript_path: Path | None = None,
) -> tuple[dict[str, Any] | None, JobCheckpoint]:
    """Resume an interrupted AI Core job idempotently from its last safe checkpoint."""
    resolved_cp = checkpoint_path.resolve(strict=True)
    if policy.role_of(resolved_cp) is not PathRole.OUTPUT:
        raise MediaError("Checkpoint fayli tasdiqlangan OUTPUT papkasi ichida bo'lishi shart.")
    resolved_index = index_path.resolve(strict=True)
    if policy.role_of(resolved_index) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise MediaError("Media index tasdiqlangan SOURCE yoki OUTPUT ichida emas.")

    checkpoint = load_checkpoint(resolved_cp)
    current_digest = hashlib.sha256(resolved_index.read_bytes()).hexdigest()
    if checkpoint.source_manifest_digest != current_digest:
        raise MediaError(
            "Media index o'zgarganligi sababli eski checkpointdan tiklash bloklandi.",
            hint=f"expected={checkpoint.source_manifest_digest[:12]}",
        )

    if checkpoint.job_state == JobState.COMPLETED:
        auto_report_path = resolved_cp.parent / "auto_report.json"
        existing_report = (
            json.loads(auto_report_path.read_text(encoding="utf-8"))
            if auto_report_path.is_file()
            else None
        )
        return existing_report, checkpoint

    state = _advance_from_recovery(checkpoint.job_state, JobState.EXPORT_PREPARATION)
    started_at = checkpoint.created_at
    pipeline_kwargs: dict[str, Any] = {
        "config": config,
        "policy": policy,
        "limit": limit,
        "sequence_name": sequence_name,
        "profile_id": checkpoint.profile_id,
    }
    if render_preset_id != "h264_delivery":
        pipeline_kwargs["render_preset_id"] = render_preset_id
    if subtitle_language != "uz":
        pipeline_kwargs["subtitle_language"] = subtitle_language
    if transcript_path is not None:
        pipeline_kwargs["transcript_path"] = transcript_path
    report = run_auto_pipeline(resolved_index, **pipeline_kwargs)
    finished_at = datetime.now(UTC)
    assert_transition(state, JobState.COMPLETED)

    ordered_specs = registry.resolve_order(("qc_inspector",))
    existing_by_id = {item.module_id: item for item in checkpoint.stage_results}
    sync_skipped = report.get("sync_status") == "skipped_by_profile"
    updated_results: list[StageResult] = []
    completed_ids: list[str] = []

    for spec in ordered_specs:
        prior = existing_by_id.get(spec.module_id)
        if prior is not None and prior.status in {StageStatus.COMPLETED, StageStatus.SKIPPED}:
            updated_results.append(prior)
        else:
            status = (
                StageStatus.SKIPPED
                if spec.module_id == "audio_sync" and sync_skipped
                else StageStatus.COMPLETED
            )
            updated_results.append(
                StageResult(
                    module_id=spec.module_id,
                    status=status,
                    started_at=started_at,
                    finished_at=finished_at,
                    implementation_version=spec.implementation_version,
                )
            )
        completed_ids.append(spec.module_id)

    resumed_checkpoint = JobCheckpoint(
        job_id=checkpoint.job_id,
        profile_id=checkpoint.profile_id,
        job_state=JobState.COMPLETED,
        completed_stage_ids=tuple(completed_ids),
        stage_results=tuple(updated_results),
        source_manifest_digest=current_digest,
        protection_policy_id=policy.policy_id,
        created_at=started_at,
        updated_at=finished_at,
    )
    save_checkpoint(resolved_cp, resumed_checkpoint)
    run_dir = Path(str(report["premiere_xml"])).parent
    run_cp_path = run_dir / "orchestration_checkpoint.json"
    if run_cp_path.resolve() != resolved_cp:
        save_checkpoint(run_cp_path, resumed_checkpoint)
    return report, resumed_checkpoint


__all__ = ["load_checkpoint", "resume_orchestrated_auto", "save_checkpoint"]
