"""Thread-safe render lifecycle, cancellation and FFmpeg progress parsing.

This module contains orchestration primitives only. It does not launch, stop,
or otherwise manage external processes and does not access media files.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from threading import Event, Lock

__all__ = [
    "RenderCancellationToken",
    "RenderCancelledError",
    "RenderJobLifecycle",
    "RenderJobState",
    "RenderProgress",
    "parse_ffmpeg_progress",
]


class RenderJobState(StrEnum):
    QUEUED = "queued"
    PREFLIGHT = "preflight"
    RENDERING = "rendering"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


_TERMINAL_STATES = frozenset(
    {RenderJobState.COMPLETED, RenderJobState.FAILED, RenderJobState.CANCELLED}
)
_ALLOWED_TRANSITIONS = {
    RenderJobState.QUEUED: frozenset(
        {RenderJobState.PREFLIGHT, RenderJobState.CANCELLED, RenderJobState.FAILED}
    ),
    RenderJobState.PREFLIGHT: frozenset(
        {RenderJobState.RENDERING, RenderJobState.CANCELLED, RenderJobState.FAILED}
    ),
    RenderJobState.RENDERING: frozenset(
        {RenderJobState.VERIFYING, RenderJobState.CANCELLED, RenderJobState.FAILED}
    ),
    RenderJobState.VERIFYING: frozenset(
        {RenderJobState.COMPLETED, RenderJobState.CANCELLED, RenderJobState.FAILED}
    ),
    RenderJobState.COMPLETED: frozenset(),
    RenderJobState.FAILED: frozenset(),
    RenderJobState.CANCELLED: frozenset(),
}


class RenderCancelledError(RuntimeError):
    """Raised when a caller observes a requested render cancellation."""


class RenderJobLifecycle:
    """Guard legal state changes for one render job; terminal states are final."""

    def __init__(self) -> None:
        self._state = RenderJobState.QUEUED
        self._lock = Lock()

    @property
    def state(self) -> RenderJobState:
        with self._lock:
            return self._state

    @property
    def is_terminal(self) -> bool:
        return self.state in _TERMINAL_STATES

    def transition(self, target: RenderJobState) -> RenderJobState:
        if not isinstance(target, RenderJobState):
            raise TypeError("target must be a RenderJobState")
        with self._lock:
            if target not in _ALLOWED_TRANSITIONS[self._state]:
                raise ValueError(
                    f"Invalid render state transition: {self._state.value} -> {target.value}"
                )
            self._state = target
            return self._state


class RenderCancellationToken:
    """Thread-safe cooperative cancellation signal.

    The process-owning executor must observe this token and apply cancellation
    only to the child process it created. This token never terminates processes.
    """

    def __init__(self) -> None:
        self._event = Event()

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def request_cancel(self) -> None:
        self._event.set()

    def raise_if_cancelled(self) -> None:
        if self.is_cancelled:
            raise RenderCancelledError("Render cancellation was requested")


@dataclass(frozen=True, slots=True)
class RenderProgress:
    """Latest parsed FFmpeg progress record; percent stays below 100 until QC."""

    frame: int | None
    fps: float | None
    out_time_us: int | None
    speed: float | None
    percent: float | None
    ended: bool


_TIME_RE = re.compile(r"^(\d+):(\d{2}):(\d{2})(?:\.(\d+))?$")


def _optional_int(value: str | None, *, field: str) -> int | None:
    if value is None or value.upper() == "N/A":
        return None
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"Invalid FFmpeg {field}: {value!r}") from exc
    if parsed < 0:
        raise ValueError(f"FFmpeg {field} cannot be negative")
    return parsed


def _optional_decimal(value: str | None, *, field: str, suffix: str = "") -> float | None:
    if value is None or value.upper() == "N/A":
        return None
    normalized = value[:-len(suffix)] if suffix and value.endswith(suffix) else value
    try:
        parsed = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid FFmpeg {field}: {value!r}") from exc
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f"FFmpeg {field} must be finite and non-negative")
    result = float(parsed)
    if not math.isfinite(result):
        raise ValueError(f"FFmpeg {field} is outside the supported numeric range")
    return result


def _parse_out_time_us(value: str | None) -> int | None:
    if value is None or value.upper() == "N/A":
        return None
    match = _TIME_RE.fullmatch(value)
    if match is None:
        raise ValueError(f"Invalid FFmpeg out_time: {value!r}")
    hours, minutes, seconds, fraction = match.groups()
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise ValueError(f"Invalid FFmpeg out_time: {value!r}")
    micros = Decimal(fraction or "0").scaleb(6 - len(fraction or "0"))
    total = (
        Decimal(int(hours) * 3600 + int(minutes) * 60 + int(seconds)) * 1_000_000
        + micros
    )
    return int(total)


def parse_ffmpeg_progress(
    lines: Iterable[str],
    *,
    total_frames: int | None = None,
    duration_us: int | None = None,
) -> RenderProgress:
    """Parse one FFmpeg -progress key=value block into a bounded progress value.

    FFmpeg's legacy out_time_ms field is expressed in microseconds as well.
    A parsed progress=end marker is not render success: the caller must still
    wait for process exit, FFprobe QC and source-integrity verification.
    """
    if total_frames is not None and total_frames <= 0:
        raise ValueError("total_frames must be positive when provided")
    if duration_us is not None and duration_us <= 0:
        raise ValueError("duration_us must be positive when provided")

    values: dict[str, str] = {}
    for line in lines:
        if not isinstance(line, str):
            raise TypeError("FFmpeg progress lines must be strings")
        key, separator, value = line.strip().partition("=")
        if separator and key:
            values[key] = value

    frame = _optional_int(values.get("frame"), field="frame")
    fps = _optional_decimal(values.get("fps"), field="fps")
    speed = _optional_decimal(values.get("speed"), field="speed", suffix="x")
    out_time_us = _optional_int(values.get("out_time_us"), field="out_time_us")
    if out_time_us is None:
        out_time_us = _optional_int(values.get("out_time_ms"), field="out_time_ms")
    if out_time_us is None:
        out_time_us = _parse_out_time_us(values.get("out_time"))

    progress_marker = values.get("progress")
    if progress_marker not in (None, "continue", "end"):
        raise ValueError(f"Unknown FFmpeg progress marker: {progress_marker!r}")

    raw_percent: float | None = None
    if total_frames is not None and frame is not None:
        raw_percent = frame * 100.0 / total_frames
    elif duration_us is not None and out_time_us is not None:
        raw_percent = out_time_us * 100.0 / duration_us

    # 100% is reserved for the post-QC completed state, not FFmpeg's end marker.
    percent = None if raw_percent is None else min(99.9, max(0.0, raw_percent))
    return RenderProgress(
        frame=frame,
        fps=fps,
        out_time_us=out_time_us,
        speed=speed,
        percent=percent,
        ended=progress_marker == "end",
    )
