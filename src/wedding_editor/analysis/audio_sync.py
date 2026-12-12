"""Audio-envelope synchronization for camera recordings.

Positive offsets mean camera_b starts later than camera_a. This module is
pure: it accepts decoded mono waveforms and never accesses source files.
"""

from __future__ import annotations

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
        offset_seconds=float(offset_seconds),
        confidence_db=float(confidence),
        method="fft_envelope",
        status=status,
    )
