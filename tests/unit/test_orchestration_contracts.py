"""Synthetic tests for the additive AI Core orchestration contracts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from wedding_editor.orchestration.contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from wedding_editor.orchestration.state_machine import (
    InvalidJobTransitionError,
    allowed_transitions,
    assert_transition,
    can_transition,
    transition_path_is_valid,
)


def test_job_request_accepts_separate_absolute_roots(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    request = JobRequest(source_root=source, output_root=output, profile_id="wedding_cinematic")

    assert request.schema_version == 1
    assert request.job_id
    assert request.source_root == source


@pytest.mark.parametrize("relative", [Path("source"), Path("..") / "output"])
def test_job_request_rejects_relative_roots(relative: Path, tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JobRequest(
            source_root=relative,
            output_root=tmp_path / "output",
            profile_id="wedding_cinematic",
        )


def test_job_request_rejects_nested_source_and_output(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = source / "generated"

    with pytest.raises(ValidationError, match="must not overlap"):
        JobRequest(source_root=source, output_root=output, profile_id="custom_flexible")


def test_job_request_rejects_unknown_fields(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        JobRequest(
            source_root=tmp_path / "source",
            output_root=tmp_path / "output",
            profile_id="custom_flexible",
            overwrite_sources=True,
        )


def test_stage_result_round_trip_and_confidence_bounds() -> None:
    result = StageResult(
        module_id="media_inventory",
        status=StageStatus.COMPLETED,
        output_refs=("media/index.json",),
        confidence=0.95,
        implementation_version="0.1.0",
    )

    restored = StageResult.model_validate_json(result.model_dump_json())
    assert restored == result

    with pytest.raises(ValidationError):
        StageResult(
            module_id="media_inventory",
            status=StageStatus.COMPLETED,
            confidence=1.1,
            implementation_version="0.1.0",
        )


@pytest.mark.parametrize(
    "reference",
    [
        "../outside.json",
        "folder/../../outside.json",
        "C:\\outside.json",
        "D:/outside.json",
        "/outside.json",
        "",
    ],
)
def test_stage_result_rejects_unsafe_artifact_refs(reference: str) -> None:
    with pytest.raises(ValidationError):
        StageResult(
            module_id="media_inventory",
            status=StageStatus.COMPLETED,
            output_refs=(reference,),
            implementation_version="0.1.0",
        )


def test_stage_result_rejects_reversed_timestamps() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ValidationError, match="finished_at"):
        StageResult(
            module_id="scene_detection",
            status=StageStatus.COMPLETED,
            started_at=now,
            finished_at=now - timedelta(seconds=1),
            implementation_version="0.1.0",
        )


def test_checkpoint_round_trip_and_completed_stage_evidence() -> None:
    job_id = uuid4()
    stage = StageResult(
        module_id="media_inventory",
        status=StageStatus.COMPLETED,
        output_refs=("media/index.json",),
        implementation_version="0.1.0",
    )
    checkpoint = JobCheckpoint(
        job_id=job_id,
        profile_id="wedding_cinematic",
        job_state=JobState.ANALYZING,
        completed_stage_ids=("media_inventory",),
        stage_results=(stage,),
        source_manifest_digest="a" * 64,
        protection_policy_id="policy-1234",
    )

    assert JobCheckpoint.model_validate_json(checkpoint.model_dump_json()) == checkpoint


def test_checkpoint_rejects_completed_stage_without_completed_result() -> None:
    with pytest.raises(ValidationError, match="completed or skipped"):
        JobCheckpoint(
            job_id=uuid4(),
            profile_id="custom_flexible",
            job_state=JobState.PLANNING,
            completed_stage_ids=("scene_detection",),
            source_manifest_digest="b" * 64,
            protection_policy_id="policy-1234",
        )


def test_checkpoint_rejects_duplicate_stage_results() -> None:
    stage = StageResult(
        module_id="media_inventory",
        status=StageStatus.COMPLETED,
        implementation_version="0.1.0",
    )
    with pytest.raises(ValidationError, match="at most one result"):
        JobCheckpoint(
            job_id=uuid4(),
            profile_id="custom_flexible",
            job_state=JobState.ANALYZING,
            stage_results=(stage, stage),
            source_manifest_digest="c" * 64,
            protection_policy_id="policy-1234",
        )


def test_module_spec_rejects_self_dependency_and_duplicates() -> None:
    with pytest.raises(ValidationError):
        ModuleSpec(
            module_id="scene_detection",
            implementation_version="1",
            dependencies=("scene_detection",),
        )
    with pytest.raises(ValidationError):
        ModuleSpec(
            module_id="scene_detection",
            implementation_version="1",
            dependencies=("ingest", "ingest"),
        )


def test_module_spec_accepts_versioned_dependencies() -> None:
    spec = ModuleSpec(
        module_id="timeline_assembly",
        implementation_version="0.1.0",
        dependencies=("media_inventory", "scene_detection"),
        execution_class="deterministic",
    )

    assert spec.required is True
    assert spec.output_schema_version == 1


def test_state_machine_accepts_normal_and_optional_sync_paths() -> None:
    assert transition_path_is_valid(
        (
            JobState.CREATED,
            JobState.PREFLIGHT,
            JobState.INGESTING,
            JobState.ANALYZING,
            JobState.PLANNING,
            JobState.EDITING,
            JobState.QUALITY_CHECK,
            JobState.READY_FOR_REVIEW,
        )
    )
    assert can_transition(JobState.ANALYZING, JobState.SYNCHRONIZING)
    assert can_transition(JobState.ANALYZING, JobState.PLANNING)


def test_state_machine_rejects_skipping_preflight_and_terminal_reentry() -> None:
    assert not can_transition(JobState.CREATED, JobState.ANALYZING)
    assert not can_transition(JobState.COMPLETED, JobState.PREFLIGHT)
    assert allowed_transitions(JobState.FAILED) == frozenset()

    with pytest.raises(InvalidJobTransitionError, match="Invalid job transition"):
        assert_transition(JobState.CREATED, JobState.COMPLETED)


def test_state_machine_allows_cancel_and_failure_from_active_states() -> None:
    assert can_transition(JobState.ANALYZING, JobState.CANCELLED)
    assert can_transition(JobState.EXPORT_PREPARATION, JobState.FAILED)
