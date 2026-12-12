"""Phase 5 Audio Engine: loudness/true-peak measurement, speech pauses and mix plan.

All waveform operations are read-only and work purely on in-memory NumPy arrays.
"""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field


class LoudnessMeasurement(BaseModel):
    """Audio loudness and peak telemetry for QC validation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    integrated_lufs: float
    sample_peak_dbfs: float
    clipping_samples: int = Field(ge=0)
    target_lufs: float
    gain_adjustment_db: float
    loudness_ok: bool
    peak_ok: bool


class SpeechInterval(BaseModel):
    """Detected speech/active-audio segment with start/end in seconds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    rms_dbfs: float


class DuckingEnvelopePoint(BaseModel):
    """Gain attenuation point for background music during active speech."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    time_seconds: float = Field(ge=0.0)
    music_gain_db: float = Field(le=0.0)


def measure_audio_loudness(
    samples: NDArray[np.float32],
    sample_rate: int,
    *,
    target_lufs: float = -14.0,
    max_peak_dbfs: float = -1.0,
) -> LoudnessMeasurement:
    """Measure approximate integrated LUFS, peak dBFS and clipping sample count."""
    if sample_rate <= 0:
        raise ValueError("sample_rate must be positive.")
    mono = np.mean(samples, axis=1, dtype=np.float64) if samples.ndim == 2 else samples.astype(
        np.float64, copy=False
    )
    if mono.size == 0:
        raise ValueError("Audio samples cannot be empty.")
    if not np.isfinite(mono).all():
        raise ValueError("Audio samples contain non-finite values.")

    rms = float(np.sqrt(np.mean(np.square(mono))))
    peak = float(np.max(np.abs(mono)))
    clipping_samples = int(np.sum(np.abs(mono) >= 0.999))

    integrated_lufs = round(max(-70.0, 20.0 * math.log10(max(rms, 1e-6)) - 0.691), 2)
    sample_peak_dbfs = round(max(-96.0, 20.0 * math.log10(max(peak, 1e-6))), 2)
    gain_adjustment_db = round(max(-18.0, min(18.0, target_lufs - integrated_lufs)), 2)

    return LoudnessMeasurement(
        integrated_lufs=integrated_lufs,
        sample_peak_dbfs=sample_peak_dbfs,
        clipping_samples=clipping_samples,
        target_lufs=target_lufs,
        gain_adjustment_db=gain_adjustment_db,
        loudness_ok=abs(integrated_lufs - target_lufs) <= 6.0 and integrated_lufs > -60.0,
        peak_ok=sample_peak_dbfs <= max_peak_dbfs and clipping_samples == 0,
    )


def detect_speech_pauses(
    samples: NDArray[np.float32],
    sample_rate: int,
    *,
    frame_ms: float = 100.0,
    silence_threshold_dbfs: float = -34.0,
    min_speech_seconds: float = 0.4,
) -> tuple[SpeechInterval, ...]:
    """Segment active speech/foreground intervals vs pauses using short-term RMS."""
    if sample_rate <= 0 or frame_ms <= 0:
        raise ValueError("sample_rate and frame_ms must be positive.")
    mono = np.mean(samples, axis=1, dtype=np.float64) if samples.ndim == 2 else samples.astype(
        np.float64, copy=False
    )
    if mono.size == 0:
        return ()

    hop = max(1, round(sample_rate * (frame_ms / 1000.0)))
    usable = mono.size // hop * hop
    if usable == 0:
        return ()
    blocks = mono[:usable].reshape(-1, hop)
    block_rms = np.sqrt(np.mean(np.square(blocks), axis=1))
    block_db = 20.0 * np.log10(np.maximum(block_rms, 1e-6))
    active = block_db >= silence_threshold_dbfs

    intervals: list[SpeechInterval] = []
    start_idx: int | None = None
    for idx, is_active in enumerate(active):
        if is_active and start_idx is None:
            start_idx = idx
        elif not is_active and start_idx is not None:
            start_s = round(start_idx * hop / sample_rate, 3)
            end_s = round(idx * hop / sample_rate, 3)
            if end_s - start_s >= min_speech_seconds:
                avg_db = float(np.mean(block_db[start_idx:idx]))
                intervals.append(
                    SpeechInterval(
                        start_seconds=start_s,
                        end_seconds=end_s,
                        rms_dbfs=round(avg_db, 2),
                    )
                )
            start_idx = None
    if start_idx is not None:
        start_s = round(start_idx * hop / sample_rate, 3)
        end_s = round(len(active) * hop / sample_rate, 3)
        if end_s - start_s >= min_speech_seconds:
            avg_db = float(np.mean(block_db[start_idx:]))
            intervals.append(
                SpeechInterval(
                    start_seconds=start_s,
                    end_seconds=end_s,
                    rms_dbfs=round(avg_db, 2),
                )
            )
    return tuple(intervals)


def build_audio_plan(
    *,
    profile_id: str | None,
    duration_seconds: float,
    has_original_audio: bool,
    has_music: bool,
    samples: NDArray[np.float32] | None = None,
    sample_rate: int = 48000,
    target_lufs: float = -14.0,
) -> dict[str, Any]:
    """Create a profile-aware audio loudness & ducking plan."""
    measurement: LoudnessMeasurement | None = None
    speech_intervals: tuple[SpeechInterval, ...] = ()
    ducking_points: list[DuckingEnvelopePoint] = []

    if samples is not None and samples.size > 0:
        measurement = measure_audio_loudness(
            samples,
            sample_rate,
            target_lufs=target_lufs,
        )
        speech_intervals = detect_speech_pauses(samples, sample_rate)
        for interval in speech_intervals:
            ducking_points.append(
                DuckingEnvelopePoint(time_seconds=interval.start_seconds, music_gain_db=-10.0)
            )
            ducking_points.append(
                DuckingEnvelopePoint(time_seconds=interval.end_seconds, music_gain_db=0.0)
            )

    mix_mode: Literal[
        "dialogue_ducked_music",
        "music_only",
        "dialogue_only",
        "silent_timeline",
    ]
    if has_original_audio and has_music:
        mix_mode = "dialogue_ducked_music"
    elif has_music:
        mix_mode = "music_only"
    elif has_original_audio:
        mix_mode = "dialogue_only"
    else:
        mix_mode = "silent_timeline"

    return {
        "schema": "ai-editor-audio-plan/1",
        "profile_id": profile_id,
        "duration_seconds": round(max(0.0, duration_seconds), 4),
        "target_lufs": target_lufs,
        "max_true_peak_dbfs": -1.0,
        "mix_mode": mix_mode,
        "loudness_measurement": measurement.model_dump(mode="json") if measurement else None,
        "speech_intervals": [item.model_dump(mode="json") for item in speech_intervals],
        "ducking_envelope": [item.model_dump(mode="json") for item in ducking_points],
        "source_policy": "read_only",
    }


__all__ = [
    "DuckingEnvelopePoint",
    "LoudnessMeasurement",
    "SpeechInterval",
    "build_audio_plan",
    "detect_speech_pauses",
    "measure_audio_loudness",
]
