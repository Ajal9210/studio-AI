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
from .runner import JobContext, OrchestrationError, ProgressEvent, run_registered_job
from .state_machine import InvalidJobTransitionError, allowed_transitions, can_transition

__all__ = [
    "InvalidJobTransitionError",
    "JobCheckpoint",
    "JobContext",
    "JobRequest",
    "JobState",
    "ModuleSpec",
    "OrchestrationError",
    "ProgressEvent",
    "StageResult",
    "StageStatus",
    "allowed_transitions",
    "can_transition",
    "run_registered_job",
]
