"""Sequential AI Core orchestration with source-integrity gates.

This runner coordinates registered adapters only. It does not invoke network
providers, render engines or Premiere, and it never grants adapters write
access to source media.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from wedding_editor.core.creative_profiles import CreativeProfile, load_profile_catalog
from wedding_editor.core.errors import SourceIntegrityError
from wedding_editor.core.manifest import ManifestSession
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter

from .contracts import JobCheckpoint, JobRequest, JobState, StageResult, StageStatus
from .registry import ModuleRegistry
from .state_machine import assert_transition


class OrchestrationError(RuntimeError):
    """Raised when a required stage cannot safely complete."""

    def __init__(self, message: str, checkpoint: JobCheckpoint) -> None:
        super().__init__(message)
        self.checkpoint = checkpoint


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    job_id: UUID
    module_id: str
    completed: int
    total: int
    state: JobState


@dataclass(slots=True)
class JobContext:
    """Narrow adapter context; source paths are read-only by policy."""

    request: JobRequest
    profile: CreativeProfile
    policy: ProtectionPolicy
    writer: SafeWriter
    workspace: Path
    source_paths: tuple[Path, ...]
    values: dict[str, Any] = field(default_factory=dict)
    cancellation_requested: Callable[[], bool] = lambda: False


ProgressCallback = Callable[[ProgressEvent], None]
ApprovalCallback = Callable[[JobCheckpoint], bool]


def run_registered_job(
    request: JobRequest,
    *,
    registry: ModuleRegistry,
    requested_module_ids: Sequence[str],
    stage_states: Mapping[str, JobState],
    policy: ProtectionPolicy,
    source_paths: Sequence[Path],
    cancellation_requested: Callable[[], bool] = lambda: False,
    on_progress: ProgressCallback | None = None,
    approval_granted: ApprovalCallback = lambda _checkpoint: False,
    resume_from: JobCheckpoint | None = None,
) -> JobCheckpoint:
    """Run a sequential module plan and persist every checkpoint.

    stage_states explicitly maps each module to a lifecycle state. Modules
    assigned to the same state may run consecutively. A successful plan must
    reach EXPORT_PREPARATION before the final source-integrity gate.
    """
    source_root = request.source_root.resolve(strict=True)
    if not source_root.is_dir() or policy.role_of(source_root) is not PathRole.SOURCE:
        raise ValueError(
            "Job source_root must be an existing directory inside an approved SOURCE root."
        )
    if policy.role_of(request.output_root) is not PathRole.OUTPUT:
        raise ValueError("Job output_root is not inside the approved OUTPUT root.")
    if request.output_root.resolve() != policy.output_root.resolve():
        raise ValueError("Job output_root must equal the configured policy output root.")

    profile = load_profile_catalog().get(request.profile_id)
    modules = registry.resolve_order(requested_module_ids)
    if not modules:
        raise ValueError("A job must request at least one registered module.")
    missing_states = [
        module.module_id for module in modules if module.module_id not in stage_states
    ]
    if missing_states:
        raise ValueError(f"Lifecycle state is missing for modules: {', '.join(missing_states)}")

    previous_state = JobState.PREFLIGHT
    for module in modules:
        target_state = stage_states[module.module_id]
        if target_state != previous_state:
            assert_transition(previous_state, target_state)
        previous_state = target_state
    if previous_state is not JobState.EXPORT_PREPARATION:
        raise ValueError("The final registered module must reach EXPORT_PREPARATION.")

    approved_sources = tuple(Path(path).resolve(strict=True) for path in source_paths)
    if not approved_sources:
        raise ValueError("At least one approved source media file is required.")
    for source in approved_sources:
        if (
            not source.is_relative_to(source_root)
            or policy.role_of(source) is not PathRole.SOURCE
            or not source.is_file()
        ):
            raise ValueError(
                f"Source manifest path is not inside the selected source root: {source}"
            )

    workspace = policy.output_root / "jobs" / str(request.job_id)
    if policy.role_of(workspace) is not PathRole.OUTPUT:
        raise ValueError("Job workspace escaped the approved output root.")
    writer = SafeWriter(workspace)
    manifest = ManifestSession(policy=policy, writer=writer, paths=approved_sources)

    if resume_from is None:
        writer.ensure_root(fresh=True)
        source_manifest = manifest.begin()
        results: list[StageResult] = []
        completed_ids: list[str] = []
        created_at = datetime.now(UTC)
        state = JobState.CREATED
    else:
        if resume_from.job_state is not JobState.WAITING_FOR_USER:
            raise ValueError("Only WAITING_FOR_USER checkpoints can be resumed safely.")
        if resume_from.job_id != request.job_id:
            raise ValueError("Resume checkpoint job_id does not match the request.")
        if resume_from.profile_id != request.profile_id:
            raise ValueError("Resume checkpoint profile_id does not match the request.")
        if resume_from.protection_policy_id != policy.policy_id:
            raise ValueError("Resume checkpoint protection policy does not match.")
        if workspace.is_symlink() or not workspace.is_dir():
            raise ValueError("Resume workspace is missing or is not a regular directory.")
        writer.ensure_root(fresh=False)
        source_manifest = manifest.resume()
        if writer.exists("checkpoint.json"):
            try:
                stored_checkpoint = JobCheckpoint.model_validate(
                    json.loads(writer.path("checkpoint.json").read_text(encoding="utf-8"))
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError("Persisted checkpoint is missing or invalid.") from exc
        else:
            raise ValueError("Persisted checkpoint file is missing.")
        if stored_checkpoint != resume_from:
            raise ValueError("Supplied checkpoint differs from the persisted checkpoint.")
        result_ids = tuple(result.module_id for result in resume_from.stage_results)
        expected_prefix = tuple(module.module_id for module in modules[: len(result_ids)])
        if not result_ids or result_ids != expected_prefix:
            raise ValueError("Resume checkpoint does not contain a valid completed module prefix.")
        if stage_states[result_ids[-1]] is not JobState.READY_FOR_REVIEW:
            raise ValueError("Resume checkpoint must stop immediately after the review stage.")
        remaining_modules = modules[len(result_ids) :]
        if not remaining_modules or any(
            stage_states[module.module_id] is not JobState.EXPORT_PREPARATION
            for module in remaining_modules
        ):
            raise ValueError("Only export-preparation modules may remain after review.")
        results = list(resume_from.stage_results)
        completed_ids = list(resume_from.completed_stage_ids)
        expected_completed = [
            result.module_id
            for result in results
            if result.status in {StageStatus.COMPLETED, StageStatus.SKIPPED}
        ]
        if completed_ids != expected_completed:
            raise ValueError("Resume checkpoint completed-stage list is inconsistent.")
        for result in results:
            _verify_output_refs(workspace, result)
        created_at = resume_from.created_at
        state = JobState.WAITING_FOR_USER

    manifest_digest = hashlib.sha256(
        json.dumps(source_manifest.to_dict(), sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()
    if resume_from is not None and manifest_digest != resume_from.source_manifest_digest:
        raise ValueError("Resume checkpoint source manifest digest does not match.")
    context = JobContext(
        request=request,
        profile=profile,
        policy=policy,
        writer=writer,
        workspace=workspace,
        source_paths=approved_sources,
        cancellation_requested=cancellation_requested,
    )

    updated_at_floor = resume_from.updated_at if resume_from is not None else created_at

    def checkpoint(next_state: JobState) -> JobCheckpoint:
        nonlocal state, updated_at_floor
        if next_state != state:
            assert_transition(state, next_state)
            state = next_state
        now = max(datetime.now(UTC), created_at, updated_at_floor)
        updated_at_floor = now
        snapshot = JobCheckpoint(
            job_id=request.job_id,
            profile_id=request.profile_id,
            job_state=state,
            completed_stage_ids=tuple(completed_ids),
            stage_results=tuple(results),
            source_manifest_digest=manifest_digest,
            protection_policy_id=policy.policy_id,
            created_at=created_at,
            updated_at=now,
        )
        writer.write_json("checkpoint.json", snapshot.model_dump(mode="json"), overwrite=True)
        return snapshot

    if resume_from is None:
        checkpoint(JobState.PREFLIGHT)
    else:
        waiting_checkpoint = checkpoint(JobState.WAITING_FOR_USER)
        if not approval_granted(waiting_checkpoint):
            return waiting_checkpoint
        checkpoint(JobState.EXPORT_PREPARATION)

    try:
        prior_result_ids = {result.module_id for result in results}
        for index, module in enumerate(modules, start=1):
            if module.module_id in prior_result_ids:
                continue
            if cancellation_requested():
                manifest.checkpoint()
                return checkpoint(JobState.CANCELLED)

            target_state = stage_states[module.module_id]
            if target_state != state:
                checkpoint(target_state)

            started_at = datetime.now(UTC)
            try:
                result = registry.get(module.module_id).executor(context)
                if result.module_id != module.module_id:
                    raise ValueError("Adapter returned a result for a different module.")
            except Exception as exc:
                result = StageResult(
                    module_id=module.module_id,
                    status=StageStatus.FAILED,
                    warnings=(f"adapter_exception:{type(exc).__name__}",),
                    started_at=started_at,
                    finished_at=datetime.now(UTC),
                    implementation_version=module.implementation_version,
                )

            if result.status in {StageStatus.WARNING, StageStatus.SKIPPED} and module.required:
                result = StageResult(
                    **{
                        **result.model_dump(),
                        "status": StageStatus.FAILED,
                        "warnings": (
                            *result.warnings,
                            "required_module_noncompletion_blocks_delivery",
                        ),
                    }
                )
            elif result.status is StageStatus.FAILED and not module.required:
                result = StageResult(
                    **{
                        **result.model_dump(),
                        "status": StageStatus.WARNING,
                        "warnings": (*result.warnings, "optional_module_failed"),
                    }
                )

            results.append(result)

            if result.status is StageStatus.FAILED:
                manifest.checkpoint()
                failed = checkpoint(JobState.FAILED)
                raise OrchestrationError(f"Required module failed: {module.module_id}", failed)

            _verify_output_refs(workspace, result)
            manifest.checkpoint()
            if result.status in {StageStatus.COMPLETED, StageStatus.SKIPPED}:
                completed_ids.append(module.module_id)
            if on_progress is not None:
                on_progress(
                    ProgressEvent(
                        job_id=request.job_id,
                        module_id=module.module_id,
                        completed=index,
                        total=len(modules),
                        state=state,
                    )
                )
            current_checkpoint = checkpoint(state)
            if state is JobState.READY_FOR_REVIEW and not approval_granted(current_checkpoint):
                return checkpoint(JobState.WAITING_FOR_USER)

        manifest.end()
        return checkpoint(JobState.COMPLETED)
    except OrchestrationError:
        raise
    except SourceIntegrityError:
        if not writer.exists("manifest.end.json"):
            with suppress(SourceIntegrityError):
                manifest.end()
        if state not in {JobState.CANCELLED, JobState.COMPLETED, JobState.FAILED}:
            failed = checkpoint(JobState.FAILED)
            raise OrchestrationError("Source integrity gate failed.", failed) from None
        raise
    except Exception as exc:
        if state not in {JobState.CANCELLED, JobState.COMPLETED, JobState.FAILED}:
            failed = checkpoint(JobState.FAILED)
            raise OrchestrationError(
                f"AI Core job stopped safely: {type(exc).__name__}", failed
            ) from exc
        raise


def _verify_output_refs(workspace: Path, result: StageResult) -> None:
    """Every declared output must be a real file inside this job workspace."""
    root = workspace.resolve(strict=True)
    for reference in result.output_refs:
        target = (root / reference).resolve(strict=False)
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError(
                f"Declared stage output is missing or outside job workspace: {reference}"
            )
