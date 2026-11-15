"""AI Core orchestration contracts and lifecycle primitives.

The package is additive: existing analysis, editing and render modules remain
independent and are wrapped by adapters in later implementation steps.
"""

from __future__ import annotations

from .desktop_pipeline import (
    DesktopPipelinePlan,
    build_desktop_pipeline_plan,
    run_desktop_pipeline_job,
)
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
    "DesktopPipelinePlan",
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
    "build_desktop_pipeline_plan",
    "can_transition",
    "run_desktop_pipeline_job",
    "run_registered_job",
]

