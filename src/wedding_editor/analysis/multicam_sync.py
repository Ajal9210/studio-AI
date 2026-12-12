"""Windowed multi-camera audio synchronization with drift diagnostics.

This module is pure: it consumes decoded waveforms and never opens or writes
media files. Positive offsets mean the candidate camera starts later than the
reference camera. No timeline is modified or exported automatically.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import SyncResult

from .audio_sync import estimate_audio_offset


@dataclass(frozen=True, slots=True)
class SyncSegment:
    """One local alignment measurement at a point in the recording."""

    reference_start_seconds: float
    offset_seconds: float
    offset_frames: int
    confidence_db: float
    status: Literal["ok", "low_confidence"]


@dataclass(frozen=True, slots=True)
class CameraSync:
    """Candidate camera alignment and clock-drift assessment."""

    camera_id: str
    offset_seconds: float
    offset_frames: int
    confidence_db: float
    drift_ppm: float | None
    drift_status: Literal["estimated", "insufficient_windows", "review_required"]
    status: Literal["ok", "low_confidence"]
    segments: tuple[SyncSegment, ...]


@dataclass(frozen=True, slots=True)
class MulticamSyncReport:
    """Immutable report for a two- or three-camera synchronization pass."""

    schema: Literal["studio-ai-multicam-sync/1"]
    reference_camera: str
    sample_rate: int
    sequence_fps: float
    cameras: tuple[CameraSync, ...]
    source_policy: Literal["read_only"] = "read_only"
    automatic_timeline_alignment: bool = False


def _as_mono_float32(camera_id: str, samples: NDArray[np.float32]) -> NDArray[np.float32]:
    audio = np.asarray(samples, dtype=np.float32)
    if audio.ndim == 2:
        audio = np.mean(audio, axis=1, dtype=np.float32)
    if audio.ndim != 1 or audio.size < 2:
        raise MediaError(f"{camera_id}: audio 1D yoki stereo 2D bo'lishi kerak.")
    if not np.isfinite(audio).all():
        raise MediaError(f"{camera_id}: audio NaN yoki infinity qiymatlarini o'z ichiga oladi.")
    return audio


def _round_frames(seconds: float, sequence_fps: float) -> int:
    value = seconds * sequence_fps
    return int(np.sign(value) * np.floor(abs(value) + 0.5))


def _window_starts(
    reference_duration: float,
    candidate_duration: float,
    initial_offset: float,
    window_seconds: float,
    step_seconds: float,
) -> list[float]:
    first = max(0.0, -initial_offset)
    last = min(
        reference_duration - window_seconds,
        candidate_duration - initial_offset - window_seconds,
    )
    if last < first:
        return []
    count = int(np.floor((last - first) / step_seconds)) + 1
    return [first + index * step_seconds for index in range(count)]


def _sync_camera(
    reference_id: str,
    camera_id: str,
    reference: NDArray[np.float32],
    candidate: NDArray[np.float32],
    *,
    sample_rate: int,
    sequence_fps: float,
    window_seconds: float,
    step_seconds: float,
    max_initial_offset_seconds: float,
    max_local_adjustment_seconds: float,
    min_confidence_db: float,
    max_abs_drift_ppm: float,
) -> CameraSync:
    coarse: SyncResult = estimate_audio_offset(
        reference_id,
        camera_id,
        reference,
        candidate,
        sample_rate=sample_rate,
        sequence_fps=sequence_fps,
        max_offset_seconds=max_initial_offset_seconds,
        min_confidence_db=min_confidence_db,
    )
    initial_offset = coarse.offset_frames / sequence_fps
    reference_duration = reference.size / sample_rate
    candidate_duration = candidate.size / sample_rate
    effective_window = min(window_seconds, reference_duration / 2, candidate_duration / 2)
    if effective_window < 2.0:
        raise MediaError("At least 4 seconds per camera are required for drift analysis.")
    effective_step = min(step_seconds, effective_window / 2)
    starts = _window_starts(
        reference_duration,
        candidate_duration,
        initial_offset,
        effective_window,
        effective_step,
    )

    segments: list[SyncSegment] = []
    for start in starts:
        candidate_start = start + initial_offset
        ref_from = round(start * sample_rate)
        candidate_from = round(candidate_start * sample_rate)
        count = round(effective_window * sample_rate)
        ref_window = reference[ref_from : ref_from + count]
        candidate_window = candidate[candidate_from : candidate_from + count]
        if ref_window.size != count or candidate_window.size != count:
            continue
        try:
            local = estimate_audio_offset(
                reference_id,
                camera_id,
                ref_window,
                candidate_window,
                sample_rate=sample_rate,
                sequence_fps=sequence_fps,
                max_offset_seconds=max_local_adjustment_seconds,
                min_confidence_db=min_confidence_db,
            )
        except MediaError:
            continue
        residual_seconds = local.offset_frames / sequence_fps
        total_offset = initial_offset + residual_seconds
        segments.append(
            SyncSegment(
                reference_start_seconds=start,
                offset_seconds=total_offset,
                offset_frames=_round_frames(total_offset, sequence_fps),
                confidence_db=local.confidence_db,
                status="ok" if local.status == "ok" else "low_confidence",
            )
        )

    reliable = [segment for segment in segments if segment.status == "ok"]
    measurements = reliable if reliable else segments
    if measurements:
        offsets = np.asarray([item.offset_seconds for item in measurements], dtype=np.float64)
        centers = np.asarray(
            [item.reference_start_seconds + effective_window / 2 for item in measurements],
            dtype=np.float64,
        )
        final_offset = float(np.median(offsets))
        confidence = float(np.median([item.confidence_db for item in measurements]))
    else:
        final_offset = initial_offset
        confidence = coarse.confidence_db
        offsets = np.asarray([], dtype=np.float64)
        centers = np.asarray([], dtype=np.float64)

    drift_ppm: float | None = None
    drift_status: Literal["estimated", "insufficient_windows", "review_required"]
    if len(reliable) >= 2 and float(np.ptp(centers)) > 0:
        slope = float(np.polyfit(centers, offsets, 1)[0])
        drift_ppm = slope * 1_000_000.0
        drift_status = (
            "estimated" if abs(drift_ppm) <= max_abs_drift_ppm else "review_required"
        )
    else:
        drift_status = "insufficient_windows"

    status: Literal["ok", "low_confidence"] = (
        "ok"
        if reliable and confidence >= min_confidence_db and drift_status != "review_required"
        else "low_confidence"
    )
    return CameraSync(
        camera_id=camera_id,
        offset_seconds=final_offset,
        offset_frames=_round_frames(final_offset, sequence_fps),
        confidence_db=confidence,
        drift_ppm=drift_ppm,
        drift_status=drift_status,
        status=status,
        segments=tuple(segments),
    )


def estimate_multicam_sync(
    audio_by_camera: Mapping[str, NDArray[np.float32]],
    *,
    sample_rate: int = 16_000,
    sequence_fps: float = 25.0,
    window_seconds: float = 12.0,
    step_seconds: float = 6.0,
    max_initial_offset_seconds: float = 600.0,
    max_local_adjustment_seconds: float = 0.75,
    min_confidence_db: float = 8.0,
    max_abs_drift_ppm: float = 5_000.0,
) -> MulticamSyncReport:
    """Estimate offsets and long-recording drift for two or three cameras.

    The first camera in insertion order is the reference. The returned offsets
    are relative to it. Low-confidence windows remain visible for manual review.
    This function does not write files or modify source waveforms.
    """
    if not 2 <= len(audio_by_camera) <= 3:
        raise ValueError("Multicam Sync hozircha 2 yoki 3 ta kamerani qo'llab-quvvatlaydi.")
    if sample_rate <= 0 or sequence_fps <= 0:
        raise ValueError("Sample rate va sequence FPS musbat bo'lishi kerak.")
    if (
        window_seconds < 2.0
        or step_seconds <= 0
        or max_initial_offset_seconds <= 0
        or max_local_adjustment_seconds <= 0
        or min_confidence_db <= 0
        or max_abs_drift_ppm <= 0
    ):
        raise ValueError("Sync parameters must be positive.")

    normalized = {
        camera_id: _as_mono_float32(camera_id, samples)
        for camera_id, samples in audio_by_camera.items()
    }
    if any(not camera_id.strip() for camera_id in normalized):
        raise ValueError("Camera ID bo'sh bo'lishi mumkin emas.")

    reference_id = next(iter(normalized))
    reference = normalized[reference_id]
    cameras = tuple(
        _sync_camera(
            reference_id,
            camera_id,
            reference,
            candidate,
            sample_rate=sample_rate,
            sequence_fps=sequence_fps,
            window_seconds=window_seconds,
            step_seconds=step_seconds,
            max_initial_offset_seconds=max_initial_offset_seconds,
            max_local_adjustment_seconds=max_local_adjustment_seconds,
            min_confidence_db=min_confidence_db,
            max_abs_drift_ppm=max_abs_drift_ppm,
        )
        for camera_id, candidate in normalized.items()
        if camera_id != reference_id
    )
    return MulticamSyncReport(
        schema="studio-ai-multicam-sync/1",
        reference_camera=reference_id,
        sample_rate=sample_rate,
        sequence_fps=sequence_fps,
        cameras=cameras,
    )
