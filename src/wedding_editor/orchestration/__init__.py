"""AI Core orchestration contracts, lifecycle primitives and execution engine."""

from __future__ import annotations

from .contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from .engine import JobExecutionContext, JobExecutionError, JobExecutionResult, run_job
from .registry import ModuleRegistry, ModuleRegistryError
from .state_machine import (
    InvalidJobTransitionError,
    allowed_transitions,
    can_transition,
)

__all__ = [
    "InvalidJobTransitionError",
    "JobCheckpoint",
    "JobExecutionContext",
    "JobExecutionError",
    "JobExecutionResult",
    "JobRequest",
    "JobState",
    "ModuleRegistry",
    "ModuleRegistryError",
    "ModuleSpec",
    "StageResult",
    "StageStatus",
    "allowed_transitions",
    "can_transition",
    "run_job",
]
