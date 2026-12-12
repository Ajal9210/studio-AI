"""AI Core orchestration contracts, lifecycle primitives and pipeline adapter."""

from __future__ import annotations

from .contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from .recovery import load_checkpoint, save_checkpoint
from .runner import build_default_registry, resume_auto_job, run_orchestrated_auto
from .state_machine import InvalidJobTransitionError, allowed_transitions, can_transition

__all__ = [
    "InvalidJobTransitionError",
    "JobCheckpoint",
    "JobRequest",
    "JobState",
    "ModuleSpec",
    "StageResult",
    "StageStatus",
    "allowed_transitions",
    "build_default_registry",
    "can_transition",
    "load_checkpoint",
    "resume_auto_job",
    "run_orchestrated_auto",
    "save_checkpoint",
]
