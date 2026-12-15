"""AI Core execution engine for registered, safety-scoped module adapters."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from wedding_editor.core.policy import PathRole, ProtectionPolicy

from .contracts import JobCheckpoint, JobRequest, JobState, StageResult, StageStatus
from .registry import ModuleRegistry, ModuleRegistryError
from .state_machine import assert_transition


@dataclass(slots=True)
class JobExecutionContext:
    """Constrained context shared by module adapters during one job."""

    request: JobRequest
    policy: ProtectionPolicy
    writer: Any
    artifacts: dict[str, Any] = field(default_factory=dict)
    cancellation_requested: Callable[[], bool] = lambda: False


@dataclass(frozen=True, slots=True)
class JobExecutionResult:
    """Terminal or review-ready result of an AI Core job."""

    job_id: UUID
    state: JobState
    stage_results: tuple[StageResult, ...]
    checkpoint: JobCheckpoint


ProgressCallback = Callable[[str, int, int, JobState], None]
CheckpointCallback = Callable[[JobCheckpoint], None]

_PHASES: dict[str, JobState] = {
    "media_inventory": JobState.INGESTING,
    "ingest": JobState.INGESTING,
    "scene_detection": JobState.ANALYZING,
    "media_analysis": JobState.ANALYZING,
    "quality_scoring": JobState.ANALYZING,
    "camera_sync": JobState.SYNCHRONIZING,
    "synchronization": JobState.SYNCHRONIZING,
    "creative_director": JobState.PLANNING,
    "edit_planning": JobState.PLANNING,
    "timeline_assembly": JobState.EDITING,
    "editing_engine": JobState.EDITING,
    "audio_engine": JobState.ENRICHING,
    "text_engine": JobState.ENRICHING,
    "motion_engine": JobState.ENRICHING,
    "quality_inspector": JobState.QUALITY_CHECK,
    "premiere_export": JobState.EXPORT_PREPARATION,
}


class JobExecutionError(RuntimeError):
    """Raised when a required module fails or the job cannot be safely started."""


def _checkpoint(
    request: JobRequest,
    state: JobState,
    results: list[StageResult],
    source_manifest_digest: str,
    policy_id: str,
    created_at: datetime,
) -> JobCheckpoint:
    completed = tuple(
        result.module_id
        for result in results
        if result.status in {StageStatus.COMPLETED, StageStatus.SKIPPED, StageStatus.WARNING}
    )
    return JobCheckpoint(
        job_id=request.job_id,
        profile_id=request.profile_id,
        job_state=state,
        completed_stage_ids=completed,
        stage_results=tuple(results),
        options=request.options,
        source_manifest_digest=source_manifest_digest,
        protection_policy_id=policy_id,
        created_at=created_at,
        updated_at=datetime.now(UTC),
    )


def run_job(
    request: JobRequest,
    *,
    policy: ProtectionPolicy,
    writer: Any,
    registry: ModuleRegistry,
    selected_module_ids: Iterable[str],
    source_manifest_digest: str,
    checkpoint_callback: CheckpointCallback,
    progress_callback: ProgressCallback | None = None,
    cancellation_requested: Callable[[], bool] | None = None,
    resume_from: JobCheckpoint | None = None,
    initial_artifacts: dict[str, Any] | None = None,
) -> JobExecutionResult:
    """Execute the selected profile's dependency graph without writing to SOURCE.

    Module adapters receive only this job context. Required failures stop the
    pipeline; optional failures are recorded as warnings. A successful run stops
    at READY_FOR_REVIEW and never silently applies changes to Premiere.
    """
    if policy.role_of(request.source_root) is not PathRole.SOURCE:
        raise JobExecutionError("Job source_root is not an approved SOURCE path.")
    if policy.role_of(request.output_root) is not PathRole.OUTPUT:
        raise JobExecutionError("Job output_root is not an approved OUTPUT path.")
    if Path(writer.root).resolve() != request.output_root.resolve():
        raise JobExecutionError("SafeWriter root must equal the job OUTPUT root.")
    if len(source_manifest_digest) != 64 or any(
        char not in "0123456789abcdef" for char in source_manifest_digest
    ):
        raise JobExecutionError("A lowercase SHA-256 source manifest digest is required.")

    requested = tuple(selected_module_ids)
    if not requested:
        raise JobExecutionError("At least one module must be selected.")
    try:
        ordered = registry.resolve_order(requested)
    except ModuleRegistryError as exc:
        raise JobExecutionError(str(exc)) from exc

    now = datetime.now(UTC)
    completed_ids: set[str] = set()
    if resume_from is not None:
        if resume_from.job_id != request.job_id:
            raise JobExecutionError("Checkpoint job_id does not match the requested job.")
        if resume_from.profile_id != request.profile_id:
            raise JobExecutionError("Checkpoint profile_id does not match the requested profile.")
        if resume_from.source_manifest_digest != source_manifest_digest:
            raise JobExecutionError("Checkpoint source manifest digest has changed.")
        if resume_from.protection_policy_id != policy.policy_id:
            raise JobExecutionError("Checkpoint protection policy does not match.")
        if resume_from.job_state in {JobState.READY_FOR_REVIEW, JobState.COMPLETED}:
            raise JobExecutionError("Checkpoint is already complete; no resume is required.")
        requested_ids = {spec.module_id for spec in ordered}
        result_ids = {result.module_id for result in resume_from.stage_results}
        completed_ids = set(resume_from.completed_stage_ids)
        if not completed_ids.issubset(requested_ids) or not result_ids.issubset(requested_ids):
            raise JobExecutionError("Checkpoint contains modules outside the selected job plan.")
        results = [
            result
            for result in resume_from.stage_results
            if result.module_id in completed_ids
        ]
        now = resume_from.created_at
        state = JobState.RECOVERING
    else:
        results = []
        state = JobState.CREATED

    context = JobExecutionContext(
        request=request,
        policy=policy,
        writer=writer,
        artifacts=dict(initial_artifacts or {}),
        cancellation_requested=cancellation_requested or (lambda: False),
    )

    def move(target: JobState) -> None:
        nonlocal state
        if target is state:
            return
        assert_transition(state, target)
        state = target

    if resume_from is None:
        move(JobState.PREFLIGHT)
        checkpoint_callback(
            _checkpoint(request, state, results, source_manifest_digest, policy.policy_id, now)
        )
        move(JobState.INGESTING)
    else:
        checkpoint_callback(
            _checkpoint(request, state, results, source_manifest_digest, policy.policy_id, now)
        )

    for index, spec in enumerate(ordered, start=1):
        if spec.module_id in completed_ids:
            continue
        if context.cancellation_requested():
            move(JobState.CANCELLED)
            break
        target = _PHASES.get(spec.module_id, state)
        if target is not state:
            move(target)
        started = datetime.now(UTC)
        try:
            registered = registry.get(spec.module_id)
            result = registered.executor(context)
            if result.module_id != spec.module_id:
                raise JobExecutionError(
                    f"Adapter returned module_id={result.module_id!r}; "
                    f"expected {spec.module_id!r}."
                )
            if result.status is StageStatus.FAILED and not spec.required:
                result = result.model_copy(
                    update={
                        "status": StageStatus.WARNING,
                        "warnings": (
                            *result.warnings,
                            "Optional module failed; pipeline continued.",
                        ),
                    }
                )
        except Exception as exc:
            status = StageStatus.FAILED if spec.required else StageStatus.WARNING
            result = StageResult(
                module_id=spec.module_id,
                status=status,
                warnings=(f"{type(exc).__name__}: {exc}",),
                started_at=started,
                finished_at=datetime.now(UTC),
                implementation_version=spec.implementation_version,
            )
        results.append(result)
        if progress_callback is not None:
            progress_callback(spec.module_id, index, len(ordered), state)
        checkpoint_callback(
            _checkpoint(request, state, results, source_manifest_digest, policy.policy_id, now)
        )
        if result.status is StageStatus.FAILED:
            move(JobState.FAILED)
            checkpoint = _checkpoint(
                request, state, results, source_manifest_digest, policy.policy_id, now
            )
            checkpoint_callback(checkpoint)
            return JobExecutionResult(request.job_id, state, tuple(results), checkpoint)

    if state not in {JobState.CANCELLED, JobState.FAILED}:
        if state is JobState.RECOVERING:
            move(JobState.READY_FOR_REVIEW)
        if state is JobState.INGESTING:
            move(JobState.ANALYZING)
        if state in {JobState.ANALYZING, JobState.SYNCHRONIZING}:
            move(JobState.PLANNING)
        if state is JobState.PLANNING:
            move(JobState.EDITING)
        if state is JobState.EDITING:
            move(JobState.QUALITY_CHECK)
        if state is JobState.ENRICHING:
            move(JobState.QUALITY_CHECK)
        if state is JobState.QUALITY_CHECK:
            move(JobState.READY_FOR_REVIEW)
        elif state is JobState.EXPORT_PREPARATION:
            move(JobState.COMPLETED)

    checkpoint = _checkpoint(
        request, state, results, source_manifest_digest, policy.policy_id, now
    )
    checkpoint_callback(checkpoint)
    return JobExecutionResult(request.job_id, state, tuple(results), checkpoint)
