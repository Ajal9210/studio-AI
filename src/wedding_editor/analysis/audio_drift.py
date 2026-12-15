"""Windowed audio-clock drift estimation for multicamera recordings.

The estimator reports drift; it never time-stretches media or edits a timeline.
A variable-drift result must be reviewed until the Premiere handoff can represent
that timing accurately.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from math import floor, isfinite
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from wedding_editor.core.errors import MediaError

from .audio_sync import estimate_audio_offset


DriftStatus = Literal["stable", "drift_detected", "review_required", "insufficient_data"]


@dataclass(frozen=True, slots=True)
class DriftWindow:
    """One local offset measurement over a shared global-time window."""

    start_seconds: float
    end_seconds: float
    offset_seconds: float
    confidence_db: float


@dataclass(frozen=True, slots=True)
class AudioDriftEstimate:
    """Measured pairwise clock drift, with explicit unsupported/review states."""

    status: DriftStatus
    drift_ppm: float | None
    offset_start_seconds: float | None
    offset_end_seconds: float | None
    max_fit_residual_seconds: float | None
    windows: tuple[DriftWindow, ...]
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-safe report payload."""
        return {
            "status": self.status,
            "drift_ppm": self.drift_ppm,
            "offset_start_seconds": self.offset_start_seconds,
            "offset_end_seconds": self.offset_end_seconds,
            "max_fit_residual_seconds": self.max_fit_residual_seconds,
            "windows": [asdict(window) for window in self.windows],
            "reason": self.reason,
        }


def estimate_audio_drift(
    camera_a: str,
    camera_b: str,
    audio_a: NDArray[np.float32],
    audio_b: NDArray[np.float32],
    *,
    sample_rate: int,
    initial_offset_seconds: float,
    sequence_fps: float,
    window_seconds: float = 8.0,
    step_seconds: float = 6.0,
    max_windows: int = 12,
    max_residual_seconds: float = 0.75,
    min_confidence_db: float = 8.0,
    max_drift_ppm: float = 100.0,
    max_fit_residual_seconds: float = 0.08,
) -> AudioDriftEstimate:
    """Measure local offset changes across the common recording interval.

    initial_offset_seconds follows estimate_audio_offset's convention:
    positive means camera B starts later than camera A. Windows are selected
    in common global time, then local residual offsets are added to that
    coarse offset. The result is diagnostic only and never applies correction.
    """
    numeric_parameters = (
        sequence_fps,
        window_seconds,
        step_seconds,
        max_residual_seconds,
        min_confidence_db,
        max_drift_ppm,
        max_fit_residual_seconds,
        initial_offset_seconds,
    )
    if (
        sample_rate <= 0
        or not all(isfinite(value) for value in numeric_parameters)
        or sequence_fps <= 0
        or window_seconds < 2.0
        or step_seconds <= 0
        or not isinstance(max_windows, int)
        or isinstance(max_windows, bool)
        or max_windows < 3
        or max_residual_seconds <= 0
        or min_confidence_db <= 0
        or max_drift_ppm < 0
        or max_fit_residual_seconds < 0
    ):
        raise ValueError("Audio drift estimator received invalid timing parameters.")

    if audio_a.ndim not in (1, 2) or audio_b.ndim not in (1, 2):
        raise MediaError("Audio drift waveform must be mono or multi-channel.")
    if audio_a.shape[0] == 0 or audio_b.shape[0] == 0:
        raise MediaError("Audio drift waveform is empty.")
    if not np.isfinite(audio_a).all() or not np.isfinite(audio_b).all():
        raise MediaError("Audio drift waveform contains NaN or infinity.")

    duration_a = audio_a.shape[0] / sample_rate
    duration_b = audio_b.shape[0] / sample_rate
    overlap_start = max(0.0, initial_offset_seconds)
    overlap_end = min(duration_a, initial_offset_seconds + duration_b)
    overlap_duration = overlap_end - overlap_start
    if overlap_duration < window_seconds:
        return AudioDriftEstimate(
            status="insufficient_data",
            drift_ppm=None,
            offset_start_seconds=None,
            offset_end_seconds=None,
            max_fit_residual_seconds=None,
            windows=(),
            reason="Common recording interval is shorter than one drift window.",
        )

    possible_windows = floor((overlap_duration - window_seconds) / step_seconds) + 1
    window_count = min(max_windows, possible_windows)
    if window_count < 3:
        return AudioDriftEstimate(
            status="insufficient_data",
            drift_ppm=None,
            offset_start_seconds=None,
            offset_end_seconds=None,
            max_fit_residual_seconds=None,
            windows=(),
            reason="At least three separated overlap windows are required to assess drift.",
        )

    starts = np.linspace(
        overlap_start,
        overlap_end - window_seconds,
        num=window_count,
        dtype=np.float64,
    )
    measurements: list[DriftWindow] = []
    for global_start in starts:
        a_start = int(round(float(global_start) * sample_rate))
        b_start = int(round((float(global_start) - initial_offset_seconds) * sample_rate))
        window_samples = int(round(window_seconds * sample_rate))
        a_chunk = audio_a[a_start : a_start + window_samples]
        b_chunk = audio_b[b_start : b_start + window_samples]
        if a_chunk.shape[0] != window_samples or b_chunk.shape[0] != window_samples:
            continue
        try:
            local = estimate_audio_offset(
                camera_a,
                camera_b,
                a_chunk,
                b_chunk,
                sample_rate=sample_rate,
                sequence_fps=sequence_fps,
                max_offset_seconds=max_residual_seconds,
                min_confidence_db=min_confidence_db,
                min_overlap_seconds=2.0,
                min_overlap_ratio=0.70,
            )
        except MediaError as exc:
            return AudioDriftEstimate(
                status="review_required",
                drift_ppm=None,
                offset_start_seconds=None,
                offset_end_seconds=None,
                max_fit_residual_seconds=None,
                windows=tuple(measurements),
                reason=f"Local drift window could not be measured: {exc}",
            )
        if local.status != "ok":
            return AudioDriftEstimate(
                status="review_required",
                drift_ppm=None,
                offset_start_seconds=None,
                offset_end_seconds=None,
                max_fit_residual_seconds=None,
                windows=tuple(measurements),
                reason="A local drift window has insufficient correlation confidence.",
            )
        measurements.append(
            DriftWindow(
                start_seconds=float(global_start),
                end_seconds=float(global_start) + window_seconds,
                offset_seconds=initial_offset_seconds + local.offset_seconds,
                confidence_db=local.confidence_db,
            )
        )

    if len(measurements) < 3:
        return AudioDriftEstimate(
            status="insufficient_data",
            drift_ppm=None,
            offset_start_seconds=None,
            offset_end_seconds=None,
            max_fit_residual_seconds=None,
            windows=tuple(measurements),
            reason="Fewer than three valid drift windows were available.",
        )

    midpoints = np.asarray(
        [(window.start_seconds + window.end_seconds) / 2 for window in measurements],
        dtype=np.float64,
    )
    offsets = np.asarray(
        [window.offset_seconds for window in measurements],
        dtype=np.float64,
    )
    slope, intercept = np.polyfit(midpoints, offsets, deg=1)
    fitted = slope * midpoints + intercept
    fit_residual = float(np.max(np.abs(offsets - fitted)))
    drift_ppm = float(slope * 1_000_000.0)
    status: DriftStatus = (
        "drift_detected"
        if abs(drift_ppm) > max_drift_ppm
        or fit_residual > max_fit_residual_seconds
        else "stable"
    )
    return AudioDriftEstimate(
        status=status,
        drift_ppm=drift_ppm,
        offset_start_seconds=float(offsets[0]),
        offset_end_seconds=float(offsets[-1]),
        max_fit_residual_seconds=fit_residual,
        windows=tuple(measurements),
        reason=(
            "Variable audio-clock offset detected; constant-offset timeline placement is unsafe."
            if status == "drift_detected"
            else None
        ),
    )
