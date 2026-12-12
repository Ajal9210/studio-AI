"""Explicit state-transition rules for the AI Core job lifecycle."""

from __future__ import annotations

from collections.abc import Iterable

from .contracts import JobState


class InvalidJobTransitionError(ValueError):
    """Raised when a job attempts a transition not permitted by the lifecycle."""


_TRANSITIONS: dict[JobState, frozenset[JobState]] = {
    JobState.CREATED: frozenset({JobState.PREFLIGHT}),
    JobState.PREFLIGHT: frozenset({JobState.INGESTING, JobState.WAITING_FOR_USER}),
    # A composite local adapter may perform analysis, sync, planning and QC atomically.
    JobState.INGESTING: frozenset(
        {JobState.ANALYZING, JobState.QUALITY_CHECK, JobState.WAITING_FOR_USER}
    ),
    JobState.ANALYZING: frozenset(
        {JobState.SYNCHRONIZING, JobState.PLANNING, JobState.WAITING_FOR_USER}
    ),
    JobState.SYNCHRONIZING: frozenset({JobState.PLANNING, JobState.WAITING_FOR_USER}),
    JobState.PLANNING: frozenset({JobState.EDITING, JobState.WAITING_FOR_USER}),
    JobState.EDITING: frozenset(
        {JobState.ENRICHING, JobState.QUALITY_CHECK, JobState.WAITING_FOR_USER}
    ),
    JobState.ENRICHING: frozenset({JobState.QUALITY_CHECK, JobState.WAITING_FOR_USER}),
    JobState.QUALITY_CHECK: frozenset({JobState.READY_FOR_REVIEW, JobState.WAITING_FOR_USER}),
    JobState.READY_FOR_REVIEW: frozenset({JobState.EXPORT_PREPARATION, JobState.WAITING_FOR_USER}),
    JobState.EXPORT_PREPARATION: frozenset({JobState.COMPLETED, JobState.WAITING_FOR_USER}),
    JobState.WAITING_FOR_USER: frozenset(
        {
            JobState.PREFLIGHT,
            JobState.INGESTING,
            JobState.ANALYZING,
            JobState.SYNCHRONIZING,
            JobState.PLANNING,
            JobState.EDITING,
            JobState.ENRICHING,
            JobState.QUALITY_CHECK,
            JobState.READY_FOR_REVIEW,
            JobState.EXPORT_PREPARATION,
        }
    ),
    JobState.RECOVERING: frozenset(
        {
            JobState.PREFLIGHT,
            JobState.INGESTING,
            JobState.ANALYZING,
            JobState.SYNCHRONIZING,
            JobState.PLANNING,
            JobState.EDITING,
            JobState.ENRICHING,
            JobState.QUALITY_CHECK,
            JobState.READY_FOR_REVIEW,
            JobState.EXPORT_PREPARATION,
            JobState.WAITING_FOR_USER,
        }
    ),
    JobState.COMPLETED: frozenset(),
    JobState.CANCELLED: frozenset(),
    JobState.FAILED: frozenset(),
}

_TERMINAL = frozenset({JobState.COMPLETED, JobState.CANCELLED, JobState.FAILED})


def allowed_transitions(state: JobState) -> frozenset[JobState]:
    """Return the immutable set of explicitly permitted next states."""
    if state in _TERMINAL:
        return frozenset()
    return _TRANSITIONS[state] | frozenset({JobState.CANCELLED, JobState.FAILED})


def can_transition(current: JobState, target: JobState) -> bool:
    """Return whether the requested lifecycle transition is allowed."""
    return target in allowed_transitions(current)


def assert_transition(current: JobState, target: JobState) -> None:
    """Validate a transition or raise an actionable lifecycle error."""
    if not can_transition(current, target):
        permitted = ", ".join(sorted(state.value for state in allowed_transitions(current)))
        raise InvalidJobTransitionError(
            f"Invalid job transition: {current.value} -> {target.value}. "
            f"Allowed next states: {permitted or 'none'}."
        )


def transition_path_is_valid(states: Iterable[JobState]) -> bool:
    """Validate a non-empty sequence of states without mutating a job."""
    iterator = iter(states)
    try:
        previous = next(iterator)
    except StopIteration:
        return False
    return all(_advance(previous, current) for previous, current in _pairs(previous, iterator))


def _pairs(first: JobState, rest: Iterable[JobState]) -> Iterable[tuple[JobState, JobState]]:
    previous = first
    for current in rest:
        yield previous, current
        previous = current


def _advance(previous: JobState, current: JobState) -> bool:
    return can_transition(previous, current)
