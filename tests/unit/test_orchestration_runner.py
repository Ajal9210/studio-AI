"""Synthetic acceptance tests for the sequential AI Core runner."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from wedding_editor.core.errors import SourceIntegrityError
from wedding_editor.core.policy import build_policy
from wedding_editor.orchestration.contracts import (
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from wedding_editor.orchestration.registry import ModuleRegistry
from wedding_editor.orchestration.runner import OrchestrationError, run_registered_job


def _environment(tmp_path: Path) -> tuple[JobRequest, Any, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir(exist_ok=True)
    output.mkdir(exist_ok=True)
    media = source / "synthetic.bin"
    media.write_bytes(b"synthetic-media-fixture")
    policy = build_policy(sources=(source,), output_root=output)
    request = JobRequest(
        source_root=source,
        output_root=output,
        profile_id="social_reels",
    )
    return request, policy, media


def _plan(
    *,
    fail_module: str | None = None,
    optional_module: str | None = None,
    mutate_source: Path | None = None,
    omit_output: str | None = None,
) -> tuple[ModuleRegistry, tuple[str, ...], dict[str, JobState]]:
    registry = ModuleRegistry()
    modules = (
        ("ingest", (), JobState.INGESTING),
        ("analyze", ("ingest",), JobState.ANALYZING),
        ("plan", ("analyze",), JobState.PLANNING),
        ("edit", ("plan",), JobState.EDITING),
        ("qc", ("edit",), JobState.QUALITY_CHECK),
        ("review", ("qc",), JobState.READY_FOR_REVIEW),
        ("package", ("review",), JobState.EXPORT_PREPARATION),
    )
    requested: list[str] = []
    states: dict[str, JobState] = {}
    for module_id, dependencies, state in modules:
        required = module_id != optional_module
        spec = ModuleSpec(
            module_id=module_id,
            implementation_version="synthetic-1",
            required=required,
            dependencies=dependencies,
        )

        def execute(
            context: Any,
            current_id: str = module_id,
        ) -> StageResult:
            if current_id == fail_module:
                return StageResult(
                    module_id=current_id,
                    status=StageStatus.FAILED,
                    warnings=("synthetic_failure",),
                    implementation_version="synthetic-1",
                )
            if current_id == optional_module:
                raise RuntimeError("synthetic optional adapter failure")
            if current_id == "analyze" and mutate_source is not None:
                mutate_source.write_bytes(b"mutated-by-fault-injection")
            output_ref = f"artifacts/{current_id}.json"
            if current_id != omit_output:
                context.writer.write_json(output_ref, {"module": current_id})
            return StageResult(
                module_id=current_id,
                status=StageStatus.COMPLETED,
                output_refs=(output_ref,),
                confidence=0.99,
                implementation_version="synthetic-1",
            )

        registry.register(spec, execute)
        requested.append(module_id)
        states[module_id] = state
    return registry, tuple(requested), states


def _run(
    tmp_path: Path,
    *,
    fail_module: str | None = None,
    optional_module: str | None = None,
    mutate_source: Path | None = None,
    omit_output: str | None = None,
    cancellation_requested: Callable[[], bool] = lambda: False,
) -> Any:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan(
        fail_module=fail_module,
        optional_module=optional_module,
        mutate_source=mutate_source,
        omit_output=omit_output,
    )
    return run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
        cancellation_requested=cancellation_requested,
        approval_granted=lambda _checkpoint: True,
    )


def test_synthetic_job_runs_all_stages_and_persists_checkpoint(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    before = media.read_bytes()
    registry, requested, states = _plan()
    progress = []

    checkpoint = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
        on_progress=progress.append,
        approval_granted=lambda _checkpoint: True,
    )

    workspace = policy.output_root / "jobs" / str(request.job_id)
    assert checkpoint.job_state is JobState.COMPLETED
    assert checkpoint.completed_stage_ids == requested
    assert len(checkpoint.stage_results) == len(requested)
    assert len(progress) == len(requested)
    assert (workspace / "checkpoint.json").is_file()
    assert (workspace / "manifest.end.json").is_file()
    assert all((workspace / "artifacts" / f"{name}.json").is_file() for name in requested)
    assert media.read_bytes() == before


def test_optional_module_failure_is_downgraded_to_warning(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan(optional_module="analyze")

    checkpoint = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
        approval_granted=lambda _checkpoint: True,
    )

    failed = next(result for result in checkpoint.stage_results if result.module_id == "analyze")
    assert checkpoint.job_state is JobState.COMPLETED
    assert failed.status is StageStatus.WARNING
    assert "optional_module_failed" in failed.warnings
    assert "analyze" not in checkpoint.completed_stage_ids


def test_required_module_failure_blocks_delivery_and_saves_checkpoint(tmp_path: Path) -> None:
    with pytest.raises(OrchestrationError, match="Required module failed") as caught:
        _run(tmp_path, fail_module="analyze")

    assert caught.value.checkpoint.job_state is JobState.FAILED
    assert caught.value.checkpoint.stage_results[-1].status is StageStatus.FAILED
    workspace = tmp_path / "output" / "jobs" / str(caught.value.checkpoint.job_id)
    assert (workspace / "checkpoint.json").is_file()


def test_cancellation_stops_at_safe_stage_boundary(tmp_path: Path) -> None:
    calls = 0

    def cancel_after_first_stage() -> bool:
        nonlocal calls
        calls += 1
        return calls > 1

    checkpoint = _run(tmp_path, cancellation_requested=cancel_after_first_stage)

    assert checkpoint.job_state is JobState.CANCELLED
    assert checkpoint.completed_stage_ids == ("ingest",)
    assert len(checkpoint.stage_results) == 1


def test_source_mutation_is_detected_and_delivery_is_blocked(tmp_path: Path) -> None:
    media = tmp_path / "source" / "synthetic.bin"
    with pytest.raises(OrchestrationError, match="Source integrity gate failed") as caught:
        _run(tmp_path, mutate_source=media)

    workspace = tmp_path / "output" / "jobs" / str(caught.value.checkpoint.job_id)
    assert (workspace / "manifest.end.json").is_file()
    assert (workspace / "manifest.diff.json").is_file()
    assert caught.value.checkpoint.completed_stage_ids == ("ingest",)


def test_missing_declared_output_blocks_job(tmp_path: Path) -> None:
    with pytest.raises(OrchestrationError, match="stopped safely") as caught:
        _run(tmp_path, omit_output="analyze")

    assert "analyze" not in caught.value.checkpoint.completed_stage_ids


def test_plan_must_end_at_export_preparation(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()
    states["package"] = JobState.READY_FOR_REVIEW

    with pytest.raises(ValueError, match="must reach EXPORT_PREPARATION"):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
        )


def test_unknown_profile_is_rejected_before_workspace_creation(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    request = request.model_copy(update={"profile_id": "unknown_profile"})
    registry, requested, states = _plan()

    with pytest.raises(ValueError, match="Unknown creative profile"):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
        )
    assert list(policy.output_root.iterdir()) == []


def test_review_gate_waits_for_explicit_approval(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()

    checkpoint = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
    )

    assert checkpoint.job_state is JobState.WAITING_FOR_USER
    assert checkpoint.completed_stage_ids[-1] == "review"
    assert "package" not in checkpoint.completed_stage_ids


def test_waiting_checkpoint_resumes_after_explicit_approval(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()

    waiting = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
        approval_granted=lambda _checkpoint: False,
    )
    assert waiting.job_state is JobState.WAITING_FOR_USER
    assert waiting.completed_stage_ids[-1] == "review"

    resumed = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
        approval_granted=lambda _checkpoint: True,
        resume_from=waiting,
    )

    workspace = policy.output_root / "jobs" / str(request.job_id)
    assert resumed.job_state is JobState.COMPLETED
    assert resumed.completed_stage_ids == requested
    assert (workspace / "artifacts" / "package.json").is_file()
    assert media.read_bytes() == b"synthetic-media-fixture"


def test_resume_rejects_changed_source_and_persists_diagnostic(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()
    waiting = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
    )
    media.write_bytes(b"changed-after-review")

    with pytest.raises(SourceIntegrityError):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
            approval_granted=lambda _checkpoint: True,
            resume_from=waiting,
        )

    workspace = policy.output_root / "jobs" / str(request.job_id)
    assert (workspace / "manifest.resume.diff.json").is_file()
    assert not (workspace / "artifacts" / "package.json").exists()


def test_resume_rejects_missing_completed_artifact(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()
    waiting = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
    )
    workspace = policy.output_root / "jobs" / str(request.job_id)
    (workspace / "artifacts" / "ingest.json").unlink()

    with pytest.raises(ValueError, match="Declared stage output is missing"):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
            approval_granted=lambda _checkpoint: True,
            resume_from=waiting,
        )
    assert not (workspace / "artifacts" / "package.json").exists()


def test_resume_requires_matching_job_and_policy_identity(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    registry, requested, states = _plan()
    waiting = run_registered_job(
        request,
        registry=registry,
        requested_module_ids=requested,
        stage_states=states,
        policy=policy,
        source_paths=(media,),
    )
    wrong_job = waiting.model_copy(update={"job_id": __import__("uuid").uuid4()})

    with pytest.raises(ValueError, match="job_id does not match"):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
            resume_from=wrong_job,
        )

def test_source_files_must_be_inside_the_selected_source_root(tmp_path: Path) -> None:
    request, policy, media = _environment(tmp_path)
    selected = request.source_root / "selected"
    selected.mkdir()
    request = request.model_copy(update={"source_root": selected})
    registry, requested, states = _plan()

    with pytest.raises(ValueError, match="inside the selected source root"):
        run_registered_job(
            request,
            registry=registry,
            requested_module_ids=requested,
            stage_states=states,
            policy=policy,
            source_paths=(media,),
        )
