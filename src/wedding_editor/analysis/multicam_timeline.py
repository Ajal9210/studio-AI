"""Per-file multicamera timeline placement with explicit sync anchors.

This module deliberately does not infer that files in one camera folder are
continuous. Every media file must have its own absolute sequence-frame offset,
measured against the same reference clock. Source media is never opened or
modified here.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from math import isfinite
from typing import Literal, Sequence

from wedding_editor.core.models import MediaFile


SyncStatus = Literal["ok", "review_required", "failed"]


@dataclass(frozen=True, slots=True)
class SyncAnchor:
    """Measured start position for one media file on the sequence clock."""

    media_id: str
    offset_frames: int
    confidence_db: float
    status: SyncStatus = "ok"
    offset_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class TimelinePlacement:
    """A source trim placed on a dedicated camera track."""

    media_id: str
    camera: str
    track: int
    src_in_frames: int
    src_out_frames: int
    rec_in_frames: int
    rec_out_frames: int
    sync_offset_frames: int
    sync_offset_seconds: float
    confidence_db: float


@dataclass(frozen=True, slots=True)
class MultiCamTimelinePlan:
    sequence_fps_num: int
    sequence_fps_den: int
    placements: tuple[TimelinePlacement, ...]
    review_required: bool


def _round_fraction(value: Fraction) -> int:
    """Round a non-negative rational to nearest integer, ties upward."""
    if value < 0:
        raise ValueError("Only non-negative frame values can be rounded.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def build_multicam_timeline_plan(
    media_files: Sequence[MediaFile],
    anchors: Sequence[SyncAnchor],
    *,
    sequence_fps_num: int,
    sequence_fps_den: int = 1,
    min_confidence_db: float = 8.0,
) -> MultiCamTimelinePlan:
    """Build per-file track placements from measured, absolute sync anchors.

    Positive offsets mean the source starts later than sequence frame zero.
    Negative offsets trim the beginning of a source before placing its first
    visible frame at sequence frame zero. Every file needs an independent
    anchor: split recordings are never concatenated or assigned a guessed
    offset based only on their camera folder.
    """
    if sequence_fps_num <= 0 or sequence_fps_den <= 0:
        raise ValueError("Sequence FPS numerator and denominator must be positive.")
    if not isfinite(min_confidence_db) or min_confidence_db <= 0:
        raise ValueError("Minimum confidence must be positive and finite.")

    sequence_fps = Fraction(sequence_fps_num, sequence_fps_den)
    media_by_id = {item.id: item for item in media_files}
    if len(media_by_id) != len(media_files):
        raise ValueError("Media IDs must be unique.")

    anchors_by_id = {item.media_id: item for item in anchors}
    if len(anchors_by_id) != len(anchors):
        raise ValueError("Sync anchors must have unique media IDs.")
    unknown = set(anchors_by_id) - set(media_by_id)
    missing = set(media_by_id) - set(anchors_by_id)
    if unknown:
        raise ValueError(f"Sync anchors reference unknown media IDs: {sorted(unknown)}")
    if missing:
        raise ValueError(f"Every media file needs its own sync anchor: {sorted(missing)}")

    cameras = sorted({item.camera for item in media_files})
    placements: list[TimelinePlacement] = []

    for media in sorted(media_files, key=lambda item: (item.camera, item.path, item.id)):
        anchor = anchors_by_id[media.id]
        if not isinstance(anchor.offset_frames, int) or isinstance(anchor.offset_frames, bool):
            raise ValueError(f"Media {media.id} sync offset must be an integer frame count.")
        if not isfinite(anchor.confidence_db):
            raise ValueError(f"Media {media.id} sync confidence must be finite.")
        if anchor.offset_seconds is not None and not isfinite(anchor.offset_seconds):
            raise ValueError(f"Media {media.id} sync offset in seconds must be finite.")
        if anchor.status != "ok" or anchor.confidence_db < min_confidence_db:
            raise ValueError(
                f"Media {media.id} sync is not approved "
                f"(status={anchor.status}, confidence_db={anchor.confidence_db:.2f})."
            )
        if media.duration_frames <= 0:
            raise ValueError(f"Media {media.id} has no usable frames.")

        source_fps = Fraction(media.fps_num, media.fps_den)
        offset_seconds = (
            Fraction(str(anchor.offset_seconds))
            if anchor.offset_seconds is not None
            else Fraction(anchor.offset_frames, 1) / sequence_fps
        )
        offset_in_sequence_frames = offset_seconds * sequence_fps
        signed_magnitude = abs(offset_in_sequence_frames)
        rounded_offset = (
            2 * signed_magnitude.numerator + signed_magnitude.denominator
        ) // (2 * signed_magnitude.denominator)
        offset_frames = rounded_offset if offset_in_sequence_frames >= 0 else -rounded_offset
        source_in = 0
        record_in = max(offset_frames, 0)
        if offset_seconds < 0:
            trim = -offset_seconds * source_fps
            source_in = (trim.numerator + trim.denominator - 1) // trim.denominator

        if source_in >= media.duration_frames:
            continue

        remaining_source_frames = media.duration_frames - source_in
        record_duration = _round_fraction(
            Fraction(remaining_source_frames) * sequence_fps / source_fps
        )
        if record_duration <= 0:
            continue

        placements.append(
            TimelinePlacement(
                media_id=media.id,
                camera=media.camera,
                track=0,
                src_in_frames=source_in,
                src_out_frames=media.duration_frames,
                rec_in_frames=record_in,
                rec_out_frames=record_in + record_duration,
                sync_offset_frames=offset_frames,
                sync_offset_seconds=float(offset_seconds),
                confidence_db=anchor.confidence_db,
            )
        )

    # Assign non-overlapping clips from one camera to the same lane. If a
    # camera has overlapping files, allocate another lane instead of silently
    # placing two clips over one another on the same Premiere track.
    track_by_media: dict[str, int] = {}
    next_track = 1
    for camera in cameras:
        lane_ends: list[int] = []
        camera_items = sorted(
            (item for item in placements if item.camera == camera),
            key=lambda item: (item.rec_in_frames, item.rec_out_frames, item.media_id),
        )
        lane_tracks: list[int] = []
        for item in camera_items:
            lane = next((i for i, end in enumerate(lane_ends) if end <= item.rec_in_frames), None)
            if lane is None:
                lane = len(lane_ends)
                lane_ends.append(item.rec_out_frames)
                lane_tracks.append(next_track)
                next_track += 1
            else:
                lane_ends[lane] = item.rec_out_frames
            track_by_media[item.media_id] = lane_tracks[lane]

    placements = [replace(item, track=track_by_media[item.media_id]) for item in placements]
    return MultiCamTimelinePlan(
        sequence_fps_num=sequence_fps_num,
        sequence_fps_den=sequence_fps_den,
        placements=tuple(placements),
        review_required=False,
    )
