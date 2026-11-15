"""AI Core orchestration contracts and lifecycle primitives.

The package is additive: existing analysis, editing and render modules remain
independent and are wrapped by adapters in later implementation steps.
"""

from __future__ import annotations

from .contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from .state_machine import InvalidJobTransitionError, allowed_transitions, can_transition
from .runner import JobContext, OrchestrationError, ProgressEvent, run_registered_job

__all__ = [
    "InvalidJobTransitionError",
    "JobCheckpoint",
    "JobContext",
    "OrchestrationError",
    "ProgressEvent",
    "JobRequest",
    "JobState",
    "ModuleSpec",
    "StageResult",
    "StageStatus",
    "allowed_transitions",
    "can_transition",
    "run_registered_job",
]
