"""Audio-envelope synchronization for camera recordings.

Positive offsets mean camera_b starts later than camera_a. This module is
pure: it accepts decoded mono waveforms and never accesses source files.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field
from scipy import signal  # type: ignore[import-untyped]

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import SyncResult


class SyncSegment(BaseModel):
    """One piecewise window estimate used for clock-drift inspection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    segment_index: int = Field(ge=0)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    offset_frames: int
    confidence_db: float
    status: Literal["ok", "low_confidence"]


class DriftSyncResult(BaseModel):
    """Piecewise multi-camera sync map including linear clock drift estimate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    camera_a: str
    camera_b: str
    base_offset_frames: int
    drift_ppm: float
    drift_seconds_per_minute: float
    confidence_db: float
    status: Literal["ok", "low_confidence"]
    segments: tuple[SyncSegment, ...]
    unresolved_ranges: tuple[tuple[float, float], ...] = ()


def _envelope(
    samples: NDArray[np.float32], sample_rate: int, hop_seconds: float
) -> NDArray[np.float64]:
    if samples.ndim == 2:
        mono = np.mean(samples, axis=1, dtype=np.float64)
    elif samples.ndim == 1:
        mono = samples.astype(np.float64, copy=False)
    else:
        raise MediaError("Audio waveform 1D yoki 2D bo'lishi kerak.")
    if mono.size < sample_rate:
        raise MediaError("Audio sinxronlash uchun yozuv juda qisqa.")
    if not np.isfinite(mono).all():
        raise MediaError("Audio waveform ichida NaN yoki infinity bor.")

    hop = max(1, round(sample_rate * hop_seconds))
    usable = mono.size // hop * hop
    blocks = mono[:usable].reshape(-1, hop)
    envelope = np.sqrt(np.mean(np.square(blocks), axis=1))
    if envelope.size < 20 or float(np.std(envelope)) < 1e-7:
        raise MediaError("Audio signalida sinxronlash uchun yetarli o'zgarish yo'q.")
    envelope -= np.mean(envelope)
    deviation = float(np.std(envelope))
    return envelope / deviation


def estimate_audio_offset(
    camera_a: str,
    camera_b: str,
    audio_a: NDArray[np.float32],
    audio_b: NDArray[np.float32],
    *,
    sample_rate: int = 16000,
    sequence_fps: float = 25.0,
    max_offset_seconds: float = 600.0,
    min_confidence_db: float = 8.0,
    hop_seconds: float = 0.01,
) -> SyncResult:
    """Estimate camera_b's start offset relative to camera_a.

    Cross-correlation is restricted to the configured search window. Confidence
    compares the winning peak to the strongest peak outside a 0.5-second guard
    band, so periodic music and repeated ambience are less likely to pass.
    """
    if sample_rate <= 0 or sequence_fps <= 0 or max_offset_seconds <= 0:
        raise ValueError("Sample rate, frame rate and search window must be positive.")
    if min_confidence_db <= 0 or hop_seconds <= 0:
        raise ValueError("Confidence and envelope hop must be positive.")

    envelope_a = _envelope(audio_a, sample_rate, hop_seconds)
    envelope_b = _envelope(audio_b, sample_rate, hop_seconds)
    correlation = signal.correlate(envelope_b, envelope_a, mode="full", method="fft")
    lags = signal.correlation_lags(envelope_b.size, envelope_a.size, mode="full")

    hop_samples = max(1, round(sample_rate * hop_seconds))
    max_lag = round(max_offset_seconds / hop_seconds)
    allowed = np.abs(lags) <= max_lag
    if not np.any(allowed):
        raise MediaError("Audio sync search window has no valid lag samples.")

    values = correlation[allowed]
    allowed_lags = lags[allowed]
    peak_index = int(np.argmax(values))
    peak_value = float(values[peak_index])
    peak_lag = int(allowed_lags[peak_index])

    guard = max(1, round(0.5 / hop_seconds))
    sidelobes = values[np.abs(allowed_lags - peak_lag) > guard]
    if sidelobes.size == 0:
        confidence = 0.0
    else:
        competing_peak = float(np.max(sidelobes))
        confidence = 20.0 * np.log10(max(peak_value, 1e-12) / max(competing_peak, 1e-12))

    offset_seconds = peak_lag * hop_samples / sample_rate
    frame_position = offset_seconds * sequence_fps
    offset_frames = int(np.sign(frame_position) * np.floor(abs(frame_position) + 0.5))
    status: Literal["ok", "low_confidence"] = (
        "ok" if confidence >= min_confidence_db else "low_confidence"
    )
    return SyncResult(
        camera_a=camera_a,
        camera_b=camera_b,
        offset_frames=offset_frames,
        confidence_db=float(confidence),
        method="fft_envelope",
        status=status,
    )


def estimate_piecewise_drift_sync(
    camera_a: str,
    camera_b: str,
    audio_a: NDArray[np.float32],
    audio_b: NDArray[np.float32],
    *,
    sample_rate: int = 16000,
    sequence_fps: float = 25.0,
    window_seconds: float = 8.0,
    step_seconds: float = 4.0,
    max_offset_seconds: float = 60.0,
    min_confidence_db: float = 6.0,
    hop_seconds: float = 0.01,
) -> DriftSyncResult:
    """Measure piecewise offsets across time windows and estimate linear clock drift."""
    global_estimate = estimate_audio_offset(
        camera_a,
        camera_b,
        audio_a,
        audio_b,
        sample_rate=sample_rate,
        sequence_fps=sequence_fps,
        max_offset_seconds=max_offset_seconds,
        min_confidence_db=min_confidence_db,
        hop_seconds=hop_seconds,
    )
    mono_a = np.mean(audio_a, axis=1) if audio_a.ndim == 2 else audio_a
    mono_b = np.mean(audio_b, axis=1) if audio_b.ndim == 2 else audio_b
    shared_samples = min(mono_a.size, mono_b.size)
    win_samples = max(sample_rate * 2, round(window_seconds * sample_rate))
    step_samples = max(sample_rate, round(step_seconds * sample_rate))

    if shared_samples < win_samples:
        seg_end = round(shared_samples / sample_rate, 3)
        seg = SyncSegment(
            segment_index=0,
            start_seconds=0.0,
            end_seconds=max(0.1, seg_end),
            offset_frames=global_estimate.offset_frames,
            confidence_db=round(global_estimate.confidence_db, 3),
            status="ok" if global_estimate.status == "ok" else "low_confidence",
        )
        unresolved = ((0.0, seg.end_seconds),) if seg.status == "low_confidence" else ()
        return DriftSyncResult(
            camera_a=camera_a,
            camera_b=camera_b,
            base_offset_frames=global_estimate.offset_frames,
            drift_ppm=0.0,
            drift_seconds_per_minute=0.0,
            confidence_db=round(global_estimate.confidence_db, 3),
            status="ok" if global_estimate.status == "ok" else "low_confidence",
            segments=(seg,),
            unresolved_ranges=unresolved,
        )

    segments: list[SyncSegment] = []
    unresolved: list[tuple[float, float]] = []
    valid_midpoints: list[float] = []
    valid_offsets_sec: list[float] = []

    cursor = 0
    seg_idx = 0
    while cursor + win_samples <= shared_samples:
        chunk_a = mono_a[cursor : cursor + win_samples].astype(np.float32, copy=False)
        chunk_b = mono_b[cursor : cursor + win_samples].astype(np.float32, copy=False)
        start_s = round(cursor / sample_rate, 3)
        end_s = round((cursor + win_samples) / sample_rate, 3)
        try:
            est = estimate_audio_offset(
                camera_a,
                camera_b,
                chunk_a,
                chunk_b,
                sample_rate=sample_rate,
                sequence_fps=sequence_fps,
                max_offset_seconds=min(max_offset_seconds, window_seconds / 2.0),
                min_confidence_db=min_confidence_db,
                hop_seconds=hop_seconds,
            )
            seg_status: Literal["ok", "low_confidence"] = (
                "ok" if est.status == "ok" else "low_confidence"
            )
            seg = SyncSegment(
                segment_index=seg_idx,
                start_seconds=start_s,
                end_seconds=end_s,
                offset_frames=est.offset_frames,
                confidence_db=round(est.confidence_db, 3),
                status=seg_status,
            )
            if seg_status == "ok":
                valid_midpoints.append((start_s + end_s) / 2.0)
                valid_offsets_sec.append(est.offset_frames / sequence_fps)
            else:
                unresolved.append((start_s, end_s))
        except MediaError:
            seg = SyncSegment(
                segment_index=seg_idx,
                start_seconds=start_s,
                end_seconds=end_s,
                offset_frames=global_estimate.offset_frames,
                confidence_db=0.0,
                status="low_confidence",
            )
            unresolved.append((start_s, end_s))
        segments.append(seg)
        seg_idx += 1
        cursor += step_samples

    drift_ppm = 0.0
    if len(valid_midpoints) >= 2:
        times = np.array(valid_midpoints, dtype=np.float64)
        offsets = np.array(valid_offsets_sec, dtype=np.float64)
        slope = float(np.polyfit(times, offsets, 1)[0])
        drift_ppm = round(slope * 1_000_000.0, 2)

    drift_sec_per_min = round((drift_ppm / 1_000_000.0) * 60.0, 5)
    overall_ok = (
        global_estimate.status == "ok"
        and len(valid_midpoints) >= max(1, len(segments) // 2)
    )
    return DriftSyncResult(
        camera_a=camera_a,
        camera_b=camera_b,
        base_offset_frames=global_estimate.offset_frames,
        drift_ppm=drift_ppm,
        drift_seconds_per_minute=drift_sec_per_min,
        confidence_db=round(global_estimate.confidence_db, 3),
        status="ok" if overall_ok else "low_confidence",
        segments=tuple(segments),
        unresolved_ranges=tuple(unresolved),
    )


__all__ = [
    "DriftSyncResult",
    "SyncSegment",
    "estimate_audio_offset",
    "estimate_piecewise_drift_sync",
]
