"""AI Core orchestration contracts, adapters, lifecycle and execution API."""

from __future__ import annotations

from .adapters import AdapterSetupError, create_default_registry
from .contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from .engine import JobExecutionContext, JobExecutionError, JobExecutionResult, run_job
from .facade import run_profile_job
from .registry import ModuleRegistry, ModuleRegistryError
from .state_machine import (
    InvalidJobTransitionError,
    allowed_transitions,
    can_transition,
)

__all__ = [
    "AdapterSetupError",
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
    "create_default_registry",
    "run_job",
    "run_profile_job",
]
