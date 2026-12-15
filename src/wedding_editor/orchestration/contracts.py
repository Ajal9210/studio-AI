"""Versioned, immutable contracts for AI Core jobs and module stages."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class JobState(StrEnum):
    """Persisted lifecycle states for an AI Editor job."""

    CREATED = "created"
    PREFLIGHT = "preflight"
    INGESTING = "ingesting"
    ANALYZING = "analyzing"
    SYNCHRONIZING = "synchronizing"
    PLANNING = "planning"
    EDITING = "editing"
    ENRICHING = "enriching"
    QUALITY_CHECK = "quality_check"
    READY_FOR_REVIEW = "ready_for_review"
    EXPORT_PREPARATION = "export_preparation"
    COMPLETED = "completed"
    WAITING_FOR_USER = "waiting_for_user"
    CANCELLED = "cancelled"
    FAILED = "failed"
    RECOVERING = "recovering"


class StageStatus(StrEnum):
    """Outcome of one registered module execution."""

    COMPLETED = "completed"
    SKIPPED = "skipped"
    WARNING = "warning"
    FAILED = "failed"


class FrozenModel(BaseModel):
    """Base for immutable, forward-incompatible-by-default contracts."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class JobRequest(FrozenModel):
    """Validated request to run one profile against one protected source root."""

    schema_version: Literal[1] = 1
    job_id: UUID = Field(default_factory=uuid4)
    source_root: Path
    output_root: Path
    profile_id: str = Field(min_length=2, max_length=48, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    sequence_name: str | None = Field(default=None, min_length=1, max_length=80)
    options: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_roots(self) -> JobRequest:
        if not self.source_root.is_absolute():
            raise ValueError("source_root must be an absolute path.")
        if not self.output_root.is_absolute():
            raise ValueError("output_root must be an absolute path.")

        source = self.source_root.resolve(strict=False)
        output = self.output_root.resolve(strict=False)
        if source == output or source.is_relative_to(output) or output.is_relative_to(source):
            raise ValueError("source_root and output_root must not overlap.")
        return self


class StageResult(FrozenModel):
    """Auditable result returned by a module adapter."""

    schema_version: Literal[1] = 1
    module_id: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    status: StageStatus
    input_refs: tuple[str, ...] = ()
    output_refs: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    started_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    implementation_version: str = Field(min_length=1, max_length=48)

    @model_validator(mode="after")
    def validate_result(self) -> StageResult:
        if self.finished_at < self.started_at:
            raise ValueError("finished_at must not be earlier than started_at.")
        for reference in (*self.input_refs, *self.output_refs):
            _validate_relative_reference(reference)
        return self


class JobCheckpoint(FrozenModel):
    """Serializable recovery point; it contains references, never media bytes."""

    schema_version: Literal[1] = 1
    job_id: UUID
    profile_id: str = Field(min_length=2, max_length=48)
    job_state: JobState
    completed_stage_ids: tuple[str, ...] = ()
    stage_results: tuple[StageResult, ...] = ()
    options: dict[str, Any] = Field(default_factory=dict)
    source_manifest_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    protection_policy_id: str = Field(min_length=4, max_length=64)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def validate_checkpoint(self) -> JobCheckpoint:
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be earlier than created_at.")
        if len(self.completed_stage_ids) != len(set(self.completed_stage_ids)):
            raise ValueError("completed_stage_ids must be unique.")
        result_ids = [result.module_id for result in self.stage_results]
        if len(result_ids) != len(set(result_ids)):
            raise ValueError("stage_results must contain at most one result per module.")
        completed_results = {
            result.module_id
            for result in self.stage_results
            if result.status in {StageStatus.COMPLETED, StageStatus.SKIPPED, StageStatus.WARNING}
        }
        if not set(self.completed_stage_ids).issubset(completed_results):
            raise ValueError(
                "completed_stage_ids must refer to completed, skipped or warning results."
            )
        return self


class ModuleSpec(FrozenModel):
    """Declared contract for one orchestration module."""

    module_id: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    implementation_version: str = Field(min_length=1, max_length=48)
    required: bool = True
    dependencies: tuple[str, ...] = ()
    input_schema_version: int = Field(default=1, ge=1)
    output_schema_version: int = Field(default=1, ge=1)
    execution_class: Literal["deterministic", "model_backed"] = "deterministic"

    @model_validator(mode="after")
    def validate_dependencies(self) -> ModuleSpec:
        if self.module_id in self.dependencies:
            raise ValueError("A module cannot depend on itself.")
        if len(self.dependencies) != len(set(self.dependencies)):
            raise ValueError("Module dependencies must be unique.")
        for dependency in self.dependencies:
            if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{1,79}", dependency):
                raise ValueError(f"Invalid dependency module ID: {dependency!r}")
        return self


def _validate_relative_reference(reference: str) -> None:
    """Reject absolute paths, traversal and Windows drive/stream syntax."""
    if not reference or "\x00" in reference:
        raise ValueError("Artifact references must be non-empty relative paths.")
    posix = PurePosixPath(reference)
    windows = PureWindowsPath(reference)
    if (
        posix.is_absolute()
        or windows.is_absolute()
        or windows.drive
        or any(part == ".." for part in (*posix.parts, *windows.parts))
    ):
        raise ValueError(f"Artifact reference must stay inside the job workspace: {reference!r}")
