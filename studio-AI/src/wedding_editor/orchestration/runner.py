"""Adapter connecting AI Core orchestration contracts to the auto pipeline."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wedding_editor.analysis.edit_preservation import SequenceSnapshot
from wedding_editor.analysis.text_engine import SupportedLanguage
from wedding_editor.automation import run_auto_pipeline
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_memory import HybridCreativeMemory
from wedding_editor.core.policy import ProtectionPolicy

from .contracts import JobCheckpoint, JobRequest, JobState, ModuleSpec, StageResult, StageStatus
from .recovery import resume_orchestrated_auto, save_checkpoint
from .registry import ModuleRegistry
from .state_machine import assert_transition

_STAGE_SPECS: tuple[ModuleSpec, ...] = (
    ModuleSpec(
        module_id="preflight",
        implementation_version="1.0.0",
        dependencies=(),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="audio_sync",
        implementation_version="1.0.0",
        dependencies=("preflight",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="scene_detection",
        implementation_version="1.0.0",
        dependencies=("preflight",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="quality_scoring",
        implementation_version="1.0.0",
        dependencies=("scene_detection",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="edl_plan",
        implementation_version="1.0.0",
        dependencies=("audio_sync", "quality_scoring"),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="xml_export",
        implementation_version="1.0.0",
        dependencies=("edl_plan",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="scene_intelligence",
        implementation_version="1.0.0",
        dependencies=("quality_scoring",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="audio_engine",
        implementation_version="1.0.0",
        dependencies=("edl_plan",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="motion_engine",
        implementation_version="1.0.0",
        dependencies=("edl_plan",),
        execution_class="deterministic",
    ),
    ModuleSpec(
        module_id="qc_inspector",
        implementation_version="1.0.0",
        dependencies=("xml_export", "scene_intelligence", "audio_engine", "motion_engine"),
        execution_class="deterministic",
    ),
)


def build_default_registry() -> ModuleRegistry:
    """Register the core production stages in deterministic dependency order."""
    registry = ModuleRegistry()
    for spec in _STAGE_SPECS:
        registry.register(
            spec,
            lambda context, stage_id=spec.module_id, ver=spec.implementation_version: StageResult(
                module_id=stage_id,
                status=StageStatus.COMPLETED,
                implementation_version=ver,
            ),
        )
    return registry


def run_orchestrated_auto(
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    profile_id: str = "wedding_cinematic",
    sequence_name: str = "AI Editor Auto Edit",
    limit: int | None = None,
    render_preset_id: str = "h264_delivery",
    subtitle_language: SupportedLanguage = "uz",
    transcript_path: Path | None = None,
    creative_memory: HybridCreativeMemory | None = None,
    user_sequence_snapshot: SequenceSnapshot | None = None,
    enforce_license: bool = False,
) -> tuple[dict[str, Any], JobCheckpoint]:
    """Execute ``run_auto_pipeline`` under validated JobState lifecycle checkpoints."""
    source_root = policy.sources[0] if policy.sources else index_path.parent
    request = JobRequest(
        source_root=source_root,
        output_root=policy.output_root,
        profile_id=profile_id,
        sequence_name=sequence_name,
    )
    registry = build_default_registry()
    ordered_specs = registry.resolve_order(("qc_inspector",))
    state = JobState.CREATED
    for next_state in (
        JobState.PREFLIGHT,
        JobState.INGESTING,
        JobState.ANALYZING,
        JobState.SYNCHRONIZING,
        JobState.PLANNING,
        JobState.EDITING,
        JobState.ENRICHING,
        JobState.QUALITY_CHECK,
        JobState.READY_FOR_REVIEW,
        JobState.EXPORT_PREPARATION,
    ):
        assert_transition(state, next_state)
        state = next_state

    started_at = datetime.now(UTC)
    pipeline_kwargs: dict[str, Any] = {
        "config": config,
        "policy": policy,
        "limit": limit,
        "sequence_name": sequence_name,
        "profile_id": profile_id,
    }
    if render_preset_id != "h264_delivery":
        pipeline_kwargs["render_preset_id"] = render_preset_id
    if subtitle_language != "uz":
        pipeline_kwargs["subtitle_language"] = subtitle_language
    if transcript_path is not None:
        pipeline_kwargs["transcript_path"] = transcript_path
    if creative_memory is not None:
        pipeline_kwargs["creative_memory"] = creative_memory
    if user_sequence_snapshot is not None:
        pipeline_kwargs["user_sequence_snapshot"] = user_sequence_snapshot
    if enforce_license:
        pipeline_kwargs["enforce_license"] = True
    report = run_auto_pipeline(index_path, **pipeline_kwargs)
    finished_at = datetime.now(UTC)
    assert_transition(state, JobState.COMPLETED)
    state = JobState.COMPLETED

    sync_skipped = report.get("sync_status") == "skipped_by_profile"
    stage_results: list[StageResult] = []
    completed_ids: list[str] = []
    for spec in ordered_specs:
        status = (
            StageStatus.SKIPPED
            if spec.module_id == "audio_sync" and sync_skipped
            else StageStatus.COMPLETED
        )
        stage_results.append(
            StageResult(
                module_id=spec.module_id,
                status=status,
                started_at=started_at,
                finished_at=finished_at,
                implementation_version=spec.implementation_version,
            )
        )
        completed_ids.append(spec.module_id)

    index_digest = hashlib.sha256(index_path.read_bytes()).hexdigest()
    checkpoint = JobCheckpoint(
        job_id=request.job_id,
        profile_id=request.profile_id,
        job_state=state,
        completed_stage_ids=tuple(completed_ids),
        stage_results=tuple(stage_results),
        source_manifest_digest=index_digest,
        protection_policy_id=policy.policy_id,
        created_at=started_at,
        updated_at=finished_at,
    )
    run_dir = Path(str(report["premiere_xml"])).parent
    checkpoint_path = run_dir / "orchestration_checkpoint.json"
    if not checkpoint_path.exists():
        save_checkpoint(checkpoint_path, checkpoint)
    return report, checkpoint


def resume_auto_job(
    checkpoint_path: Path,
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    sequence_name: str = "AI Editor Auto Edit",
    limit: int | None = None,
    render_preset_id: str = "h264_delivery",
    subtitle_language: SupportedLanguage = "uz",
    transcript_path: Path | None = None,
) -> tuple[dict[str, Any] | None, JobCheckpoint]:
    """Resume an interrupted orchestrated job from checkpoint."""
    registry = build_default_registry()
    return resume_orchestrated_auto(
        checkpoint_path,
        index_path,
        config=config,
        policy=policy,
        registry=registry,
        sequence_name=sequence_name,
        limit=limit,
        render_preset_id=render_preset_id,
        subtitle_language=subtitle_language,
        transcript_path=transcript_path,
    )


__all__ = ["build_default_registry", "resume_auto_job", "run_orchestrated_auto"]
