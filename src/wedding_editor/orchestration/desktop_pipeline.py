"""Adapters connecting AI Core to the existing local desktop auto pipeline.

The adapter runs the established media-analysis and Premiere-package pipeline
inside the AI Core job workspace. It does not execute a render or launch Premiere.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from wedding_editor.automation import run_auto_pipeline
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy

from .contracts import JobCheckpoint, JobRequest, JobState, ModuleSpec, StageResult, StageStatus
from .registry import ModuleRegistry
from .runner import JobContext, ProgressEvent, run_registered_job


@dataclass(frozen=True, slots=True)
class DesktopPipelinePlan:
    """Validated inputs and registered modules for one local desktop job."""

    request: JobRequest
    policy: ProtectionPolicy
    registry: ModuleRegistry
    requested_module_ids: tuple[str, ...]
    stage_states: Mapping[str, JobState]
    source_paths: tuple[Path, ...]


def _read_media_index(
    index_path: Path,
    policy: ProtectionPolicy,
) -> tuple[Path, dict[str, Any], tuple[Path, ...]]:
    try:
        index_file = index_path.resolve(strict=True)
    except OSError as exc:
        raise MediaError(
            "Media index does not exist or cannot be resolved.", hint=str(exc)
        ) from exc
    if policy.role_of(index_file) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise MediaError("Media index must be inside an approved SOURCE or OUTPUT root.")

    try:
        payload = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MediaError("Media index JSON could not be read.", hint=str(exc)) from exc
    if not isinstance(payload, dict) or payload.get("schema") != "wedding-media-index/1":
        raise MediaError("Unsupported media index schema.")

    raw_source_root = payload.get("source_root")
    if not isinstance(raw_source_root, str) or not raw_source_root.strip():
        raise MediaError("Media index has no valid source_root.")
    try:
        source_root = Path(raw_source_root).resolve(strict=True)
    except OSError as exc:
        raise MediaError("Media index source_root is unavailable.", hint=str(exc)) from exc
    if policy.role_of(source_root) is not PathRole.SOURCE:
        raise MediaError("Media index source_root is not an approved SOURCE directory.")

    records = payload.get("files")
    if not isinstance(records, list) or not records:
        raise MediaError("Media index contains no media files.")

    source_paths: list[Path] = []
    seen_paths: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            raise MediaError("Media index contains an invalid file record.")
        raw_relative = record.get("relative_path")
        if not isinstance(raw_relative, str) or not raw_relative.strip():
            raise MediaError("Media index contains a missing relative_path.")
        normalized = raw_relative.replace("\\", "/")
        posix_relative = PurePosixPath(normalized)
        windows_relative = PureWindowsPath(raw_relative)
        if (
            posix_relative.is_absolute()
            or windows_relative.is_absolute()
            or windows_relative.drive
            or any(part == ".." for part in posix_relative.parts)
        ):
            raise MediaError(f"Unsafe relative media path: {raw_relative}")
        try:
            source_path = (source_root / Path(*posix_relative.parts)).resolve(strict=True)
        except OSError as exc:
            raise MediaError(
                f"Indexed source media is unavailable: {raw_relative}", hint=str(exc)
            ) from exc
        if (
            not source_path.is_file()
            or not source_path.is_relative_to(source_root)
            or policy.role_of(source_path) is not PathRole.SOURCE
        ):
            raise MediaError(
                f"Indexed source media escapes the approved SOURCE root: {raw_relative}"
            )
        key = str(source_path).casefold()
        if key in seen_paths:
            raise MediaError(f"Duplicate media path in index: {raw_relative}")
        seen_paths.add(key)
        source_paths.append(source_path)

    return index_file, payload, tuple(source_paths)


def build_desktop_pipeline_plan(
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    profile_id: str,
    sequence_name: str | None = None,
    limit: int | None = None,
    render_preset_id: str = "h264_delivery",
) -> DesktopPipelinePlan:
    """Validate the media index and create a real-pipeline AI Core execution plan."""
    if limit is not None and limit < 1:
        raise ValueError("limit must be at least 1 when provided.")
    index_file, payload, source_paths = _read_media_index(index_path, policy)
    source_root = Path(str(payload["source_root"])).resolve(strict=True)
    request = JobRequest(
        source_root=source_root,
        output_root=policy.output_root,
        profile_id=profile_id,
        sequence_name=sequence_name,
        options={
            "media_index": str(index_file),
            "limit": limit,
            "render_preset_id": render_preset_id,
        },
    )

    registry = ModuleRegistry()

    def inventory_preflight(context: JobContext) -> StageResult:
        records = payload["files"]
        context.writer.write_json(
            "inventory_preflight.json",
            {
                "schema": "studio-ai-inventory-preflight/1",
                "media_index_sha256": hashlib.sha256(
                    index_file.read_bytes()
                ).hexdigest(),
                "indexed_file_count": len(records),
                "source_file_count": len(source_paths),
                "profile_id": profile_id,
                "source_policy": "read_only",
                "source_paths_exposed": False,
            },
        )
        return StageResult(
            module_id="inventory_preflight",
            status=StageStatus.COMPLETED,
            output_refs=("inventory_preflight.json",),
            implementation_version="1.0.0",
        )

    def desktop_auto_pipeline(context: JobContext) -> StageResult:
        report = run_auto_pipeline(
            index_file,
            config=config,
            policy=context.policy,
            writer=context.writer,
            limit=limit,
            sequence_name=sequence_name or "AI Editor Auto Edit",
            profile_id=profile_id,
            render_preset_id=render_preset_id,
        )
        if report.get("status") != "ready_for_premiere_import":
            raise MediaError("Desktop auto pipeline did not produce a Premiere-ready package.")
        pending = report.get("profile_settings_pending", [])
        warnings = tuple(str(item) for item in pending) if isinstance(pending, list) else ()
        return StageResult(
            module_id="desktop_auto_pipeline",
            status=StageStatus.COMPLETED,
            output_refs=(
                "sync_report.json",
                "shots.json",
                "quality_report.json",
                "edit_decisions.json",
                "edl.json",
                "premiere_import.xml",
                "render_job_report.json",
                *(("wedding_scene_review.json",) if profile_id == "wedding_cinematic" else ()),
                "auto_report.json",
            ),
            warnings=warnings,
            implementation_version="1.0.0",
        )

    def review_package(context: JobContext) -> StageResult:
        report = json.loads(context.writer.path("auto_report.json").read_text(encoding="utf-8"))
        xml_path = context.writer.path("premiere_import.xml")
        if report.get("status") != "ready_for_premiere_import" or not xml_path.is_file():
            raise MediaError("Premiere package failed the review gate.")
        render_report = report.get("render_job")
        render_ready = (
            isinstance(render_report, dict) and render_report.get("ready") is True
        )
        context.writer.write_json(
            "review_summary.json",
            {
                "schema": "studio-ai-review-summary/1",
                "status": "ready_for_user_review",
                "profile_id": profile_id,
                "premiere_xml": "premiere_import.xml",
                "render_job_ready": render_ready,
                "render_execution": "not_started",
                "premiere_launch": "not_started",
                "user_approval_required": True,
                "source_media_modified": False,
            },
        )
        return StageResult(
            module_id="review_package",
            status=StageStatus.COMPLETED,
            output_refs=("review_summary.json",),
            implementation_version="1.0.0",
        )

    def export_preparation(context: JobContext) -> StageResult:
        review = json.loads(context.writer.path("review_summary.json").read_text(encoding="utf-8"))
        report = json.loads(context.writer.path("auto_report.json").read_text(encoding="utf-8"))
        if review.get("status") != "ready_for_user_review":
            raise MediaError("Export preparation requires a valid review summary.")
        render_report = report.get("render_job")
        render_status = (
            render_report.get("status")
            if isinstance(render_report, dict)
            else "unavailable"
        )
        context.writer.write_json(
            "export_preparation.json",
            {
                "schema": "studio-ai-export-preparation/1",
                "status": "prepared_for_manual_export",
                "review_approved": True,
                "premiere_xml": "premiere_import.xml",
                "render_job_status": render_status,
                "render_execution": "not_started",
                "premiere_launch": "not_started",
                "source_media_modified": False,
                "source_policy": "read_only",
                "cloud_transfer": False,
            },
        )
        return StageResult(
            module_id="export_preparation",
            status=StageStatus.COMPLETED,
            output_refs=("export_preparation.json",),
            implementation_version="1.0.0",
        )

    registry.register(
        ModuleSpec(
            module_id="inventory_preflight",
            implementation_version="1.0.0",
        ),
        inventory_preflight,
    )
    registry.register(
        ModuleSpec(
            module_id="desktop_auto_pipeline",
            implementation_version="1.0.0",
            dependencies=("inventory_preflight",),
        ),
        desktop_auto_pipeline,
    )
    registry.register(
        ModuleSpec(
            module_id="review_package",
            implementation_version="1.0.0",
            dependencies=("desktop_auto_pipeline",),
        ),
        review_package,
    )
    registry.register(
        ModuleSpec(
            module_id="export_preparation",
            implementation_version="1.0.0",
            dependencies=("review_package",),
        ),
        export_preparation,
    )

    requested_module_ids = (
        "inventory_preflight",
        "desktop_auto_pipeline",
        "review_package",
        "export_preparation",
    )
    stage_states = {
        "inventory_preflight": JobState.INGESTING,
        "desktop_auto_pipeline": JobState.QUALITY_CHECK,
        "review_package": JobState.READY_FOR_REVIEW,
        "export_preparation": JobState.EXPORT_PREPARATION,
    }
    return DesktopPipelinePlan(
        request=request,
        policy=policy,
        registry=registry,
        requested_module_ids=requested_module_ids,
        stage_states=stage_states,
        source_paths=source_paths,
    )


def run_desktop_pipeline_job(
    plan: DesktopPipelinePlan,
    *,
    approval_granted: Callable[[JobCheckpoint], bool] = lambda _checkpoint: False,
    cancellation_requested: Callable[[], bool] = lambda: False,
    on_progress: Callable[[ProgressEvent], None] | None = None,
    resume_from: JobCheckpoint | None = None,
) -> JobCheckpoint:
    """Run or resume the real local pipeline through AI Core safety gates."""
    return run_registered_job(
        plan.request,
        registry=plan.registry,
        requested_module_ids=plan.requested_module_ids,
        stage_states=plan.stage_states,
        policy=plan.policy,
        source_paths=plan.source_paths,
        approval_granted=approval_granted,
        cancellation_requested=cancellation_requested,
        on_progress=on_progress,
        resume_from=resume_from,
    )
