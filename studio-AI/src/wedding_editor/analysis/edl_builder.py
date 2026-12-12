"""Build a contiguous 25-fps (or configured) EDL from validated shot documents.

This module is pure: it does not open, hash, copy, or modify media files.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction
from typing import Any

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem

from .shots_io import ShotsDocument


def _round_half_up(value: Fraction) -> int:
    """Round a non-negative Fraction to nearest integer, ties away from zero."""
    if value < 0:
        raise ValueError("Frame duration cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def extract_media_sync_offsets(
    sync_report: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
) -> dict[str, int]:
    """Extract per-media sequence-frame offsets from a synchronized audio report."""
    if sync_report.get("status") != "synchronized":
        return {}
    pairs = sync_report.get("pairs")
    reference = sync_report.get("reference_camera")
    if not isinstance(reference, str) or not reference or not isinstance(pairs, list):
        return {}
    camera_offsets: dict[str, int] = {reference: 0}
    for pair in pairs:
        if not isinstance(pair, Mapping) or pair.get("status") != "ok":
            continue
        camera_b = pair.get("camera_b")
        offset = pair.get("offset_frames")
        if (
            isinstance(camera_b, str)
            and camera_b
            and isinstance(offset, int)
            and not isinstance(offset, bool)
        ):
            camera_offsets[camera_b] = offset
    if len(camera_offsets) < 2:
        return {}
    media_offsets: dict[str, int] = {}
    for record in records:
        media_id = record.get("id")
        if not isinstance(media_id, str) or not media_id:
            continue
        relative = str(record.get("relative_path", "")).replace("\\", "/")
        parts = relative.split("/")
        camera = parts[-2] if len(parts) > 1 else "unknown"
        if camera in camera_offsets:
            media_offsets[media_id] = camera_offsets[camera]
    return media_offsets


def build_edl(
    documents: Sequence[ShotsDocument],
    *,
    selected_shot_ids: Sequence[str] | None = None,
    sequence: EDLSchema | None = None,
    music_id: str | None = None,
    sync_offsets: Mapping[str, int] | None = None,
) -> EDL:
    """Build an EDL in document/shot order, optionally selecting shot IDs.

    Record positions are assigned consecutively and are authoritative. Source
    in/out positions remain in each source clip's native frame timebase.
    When selected IDs are supplied, their order in the documents is preserved.
    """
    if not documents:
        raise MediaError("At least one validated shots document is required.")

    seen_media: set[str] = set()
    seen_shots: set[str] = set()
    available_ids: set[str] = set()
    ordered_shots = []

    for document in documents:
        document.validate_invariants()
        if document.media_id in seen_media:
            raise MediaError(f"Duplicate media document: {document.media_id}")
        seen_media.add(document.media_id)
        for shot in document.shots:
            if shot.id in seen_shots:
                raise MediaError(f"Duplicate shot ID: {shot.id}")
            seen_shots.add(shot.id)
            available_ids.add(shot.id)
            ordered_shots.append((document, shot))

    if selected_shot_ids is None:
        chosen_ids = available_ids
    else:
        if not selected_shot_ids:
            raise MediaError("At least one shot must be selected.")
        requested = list(selected_shot_ids)
        if any(not isinstance(shot_id, str) or not shot_id for shot_id in requested):
            raise MediaError("Selected shot IDs must be non-empty strings.")
        if len(requested) != len(set(requested)):
            raise MediaError("Selected shot IDs must not contain duplicates.")
        missing = set(requested) - available_ids
        if missing:
            raise MediaError(f"Unknown selected shot IDs: {', '.join(sorted(missing))}")
        chosen_ids = set(requested)

    sequence_schema = sequence if sequence is not None else EDLSchema()
    sequence_fps = Fraction(
        sequence_schema.sequence_fps_num,
        sequence_schema.sequence_fps_den,
    )

    if sync_offsets is not None:
        for media_id, offset in sync_offsets.items():
            if not isinstance(media_id, str) or not media_id:
                raise MediaError("Sync offset media IDs must be non-empty strings.")
            if not isinstance(offset, int) or isinstance(offset, bool):
                raise MediaError(f"Sync offset for {media_id} must be an integer frame count.")

    selected_pairs = [
        (index, document, shot)
        for index, (document, shot) in enumerate(ordered_shots)
        if shot.id in chosen_ids
    ]
    if sync_offsets:
        def _sync_sort_key(entry: tuple[int, ShotsDocument, Any]) -> tuple[Fraction, int]:
            index, document, shot = entry
            source_fps = Fraction(document.fps_num, document.fps_den)
            start_seq = Fraction(shot.start_frame) * sequence_fps / source_fps
            return (start_seq - sync_offsets.get(document.media_id, 0), index)

        selected_pairs.sort(key=_sync_sort_key)

    items: list[TimelineItem] = []
    record_cursor = 0
    for _index, document, shot in selected_pairs:
        source_fps = Fraction(document.fps_num, document.fps_den)
        source_length = shot.end_frame - shot.start_frame
        exact_record_length = Fraction(source_length) * sequence_fps / source_fps
        record_length = max(1, _round_half_up(exact_record_length))
        record_end = record_cursor + record_length
        items.append(
            TimelineItem(
                media_id=document.media_id,
                src_in_frames=shot.start_frame,
                src_out_frames=shot.end_frame,
                rec_in_frames=record_cursor,
                rec_out_frames=record_end,
                src_fps_num=document.fps_num,
                src_fps_den=document.fps_den,
            )
        )
        record_cursor = record_end

    if not items:
        raise MediaError("No shots were selected for the EDL.")
    return EDL(
        sequence=sequence_schema,
        items=tuple(items),
        music_id=music_id,
    )
