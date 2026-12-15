"""Audio-envelope synchronization for camera recordings.

Positive offsets mean camera_b starts later than camera_a. This module is
pure: it accepts decoded mono waveforms and never accesses source files.
"""

from __future__ import annotations

from math import ceil
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from scipy import signal  # type: ignore[import-untyped]

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import SyncResult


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


def _prefix_sums(values: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.concatenate((np.zeros(1, dtype=np.float64), np.cumsum(values)))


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
    hop_seconds: float = 0.005,
    min_overlap_seconds: float = 2.0,
    min_overlap_ratio: float = 0.02,
    min_peak_correlation: float = 0.25,
) -> SyncResult:
    """Estimate camera_b's start offset relative to camera_a.

    Each lag is scored using a Pearson-normalized correlation over its actual
    overlap window. This prevents short overlaps from winning merely because
    they produce a large raw correlation sum. A minimum overlap duration and
    relative overlap are required; weak absolute peaks remain review-required.
    Confidence compares the winning normalized peak to the strongest peak
    outside a 0.5-second guard band, reducing false matches on repeated audio.
    """
    if sample_rate <= 0 or sequence_fps <= 0 or max_offset_seconds <= 0:
        raise ValueError("Sample rate, frame rate and search window must be positive.")
    if min_confidence_db <= 0 or hop_seconds <= 0:
        raise ValueError("Confidence and envelope hop must be positive.")
    if min_overlap_seconds <= 0 or not 0 < min_overlap_ratio <= 1:
        raise ValueError("Minimum overlap duration and ratio must be positive.")
    if not 0 <= min_peak_correlation <= 1:
        raise ValueError("Minimum peak correlation must be between zero and one.")

    envelope_a = _envelope(audio_a, sample_rate, hop_seconds)
    envelope_b = _envelope(audio_b, sample_rate, hop_seconds)
    correlation = signal.correlate(envelope_b, envelope_a, mode="full", method="fft")
    lags = signal.correlation_lags(envelope_b.size, envelope_a.size, mode="full")
    hop_samples = max(1, round(sample_rate * hop_seconds))
    max_lag = round(max_offset_seconds / hop_seconds)
    allowed = np.abs(lags) <= max_lag
    if not np.any(allowed):
        raise MediaError("Audio sync search window has no valid lag samples.")

    allowed_lags = lags[allowed]
    start_b = np.maximum(allowed_lags, 0)
    end_b = np.minimum(envelope_b.size, envelope_a.size + allowed_lags)
    overlap = end_b - start_b
    start_a = start_b - allowed_lags
    end_a = end_b - allowed_lags
    required_overlap = max(
        ceil(min_overlap_seconds / hop_seconds),
        ceil(min_overlap_ratio * min(envelope_a.size, envelope_b.size)),
    )
    valid = overlap >= required_overlap
    if not np.any(valid):
        raise MediaError(
            "Audio recordings do not have enough overlapping material for safe sync."
        )

    prefix_a = _prefix_sums(envelope_a)
    prefix_b = _prefix_sums(envelope_b)
    sum_a = prefix_a[end_a] - prefix_a[start_a]
    sum_b = prefix_b[end_b] - prefix_b[start_b]
    square_a = _prefix_sums(np.square(envelope_a))
    square_b = _prefix_sums(np.square(envelope_b))
    sum_square_a = square_a[end_a] - square_a[start_a]
    sum_square_b = square_b[end_b] - square_b[start_b]
    overlap_float = overlap.astype(np.float64)
    cross = correlation[allowed]
    covariance = cross - (sum_a * sum_b / overlap_float)
    variance_a = np.maximum(sum_square_a - np.square(sum_a) / overlap_float, 0.0)
    variance_b = np.maximum(sum_square_b - np.square(sum_b) / overlap_float, 0.0)
    denominator = np.sqrt(variance_a * variance_b)
    valid &= denominator > 1e-12

    scores = np.full(allowed_lags.shape, -np.inf, dtype=np.float64)
    scores[valid] = covariance[valid] / denominator[valid]
    if not np.isfinite(scores).any():
        raise MediaError("Audio overlap has insufficient signal variation for safe sync.")

    peak_index = int(np.argmax(scores))
    peak_value = float(scores[peak_index])
    peak_lag = int(allowed_lags[peak_index])
    guard = max(1, round(0.5 / hop_seconds))
    sidelobes = scores[np.abs(allowed_lags - peak_lag) > guard]
    sidelobes = sidelobes[np.isfinite(sidelobes)]
    if sidelobes.size == 0:
        confidence = 0.0
    else:
        competing_peak = max(float(np.max(sidelobes)), 0.0)
        confidence = 20.0 * np.log10(
            max(peak_value, 1e-12) / max(competing_peak, 1e-12)
        )

    offset_seconds = peak_lag * hop_samples / sample_rate
    frame_position = offset_seconds * sequence_fps
    offset_frames = int(np.sign(frame_position) * np.floor(abs(frame_position) + 0.5))
    status: Literal["ok", "low_confidence"] = (
        "ok"
        if confidence >= min_confidence_db and peak_value >= min_peak_correlation
        else "low_confidence"
    )
    return SyncResult(
        camera_a=camera_a,
        camera_b=camera_b,
        offset_frames=offset_frames,
        offset_seconds=float(offset_seconds),
        confidence_db=float(confidence),
        method="fft_envelope",
        status=status,
    )
