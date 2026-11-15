"""Validate sequence snapshots bound to one completed Studio AI import."""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

ENVELOPE_SCHEMA = "studio-ai-premiere-bound-sequence-snapshot/1"
SNAPSHOT_SCHEMA = "studio-ai-premiere-sequence-snapshot/1"
HEX32 = re.compile(r"^[0-9a-f]{32}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class SnapshotError(ValueError):
    pass


def _optional_text(value: Any, field: str) -> None:
    if value is not None and (not isinstance(value, str) or not value.strip()):
        raise SnapshotError(f"{field} must be a non-empty string or null.")


def _optional_number(value: Any, field: str, *, positive: bool = False) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise SnapshotError(f"{field} must be a finite number or null.")
    if value < 0 or (positive and value <= 0):
        raise SnapshotError(f"{field} is outside its valid range.")


def _validate_tracks(tracks: Any, media_type: str) -> tuple[int, bool]:
    if not isinstance(tracks, list):
        raise SnapshotError(f"{media_type}_tracks must be a list.")
    indexes: set[int] = set()
    total_clips = 0
    incomplete = False
    for track in tracks:
        if not isinstance(track, dict):
            raise SnapshotError(f"Each {media_type} track must be an object.")
        index = track.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise SnapshotError(f"{media_type} track index must be a non-negative integer.")
        if index in indexes:
            raise SnapshotError(f"Duplicate {media_type} track index: {index}.")
        indexes.add(index)
        clips = track.get("clips")
        if not isinstance(clips, list):
            raise SnapshotError(f"{media_type} track clips must be a list.")
        count = track.get("clip_count")
        if isinstance(count, bool) or not isinstance(count, int) or count != len(clips):
            raise SnapshotError(f"{media_type} track clip_count does not match clips.")
        if track.get("read_error") is not None:
            _optional_text(track.get("read_error"), f"{media_type} track read_error")
            incomplete = True
        total_clips += count
        for clip_number, clip in enumerate(clips):
            if not isinstance(clip, dict):
                raise SnapshotError(f"{media_type} clip {clip_number} must be an object.")
            for field in ("name", "media_name", "media_path"):
                _optional_text(clip.get(field), f"{media_type} clip {field}")
            for field in ("start_seconds", "end_seconds", "in_seconds", "out_seconds"):
                _optional_number(clip.get(field), f"{media_type} clip {field}")
            start, end = clip.get("start_seconds"), clip.get("end_seconds")
            source_in, source_out = clip.get("in_seconds"), clip.get("out_seconds")
            if start is not None and end is not None and end < start:
                raise SnapshotError(f"{media_type} clip end_seconds precedes start_seconds.")
            if source_in is not None and source_out is not None and source_out < source_in:
                raise SnapshotError(f"{media_type} clip out_seconds precedes in_seconds.")
            if any(clip.get(key) is None for key in (
                "start_seconds", "end_seconds", "in_seconds", "out_seconds", "media_path"
            )):
                incomplete = True
    return total_clips, incomplete


def validate_bound_snapshot(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != ENVELOPE_SCHEMA:
        raise SnapshotError("Unsupported bound sequence snapshot envelope.")
    binding = payload.get("import_binding")
    if not isinstance(binding, dict):
        raise SnapshotError("import_binding is required.")
    if binding.get("state") != "completed":
        raise SnapshotError("Snapshot must be bound to a completed import result.")
    for key in ("command_id", "receipt_id"):
        value = binding.get(key)
        if not isinstance(value, str) or not HEX32.fullmatch(value):
            raise SnapshotError(f"{key} must be a 32-character lowercase hex ID.")
    digest = binding.get("handoff_xml_sha256")
    if not isinstance(digest, str) or not SHA256.fullmatch(digest):
        raise SnapshotError("handoff_xml_sha256 must be a lowercase SHA-256 digest.")

    snapshot = payload.get("snapshot")
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SNAPSHOT_SCHEMA:
        raise SnapshotError("Unsupported Premiere sequence snapshot.")
    if snapshot.get("status") != "read":
        raise SnapshotError("Only a readable snapshot can be evaluated; report REVIEW_REQUIRED.")
    if snapshot.get("read_only") is not True:
        raise SnapshotError("Snapshot must explicitly declare read_only=true.")
    for key in ("project_modified", "source_media_modified"):
        if snapshot.get(key) is not False:
            raise SnapshotError(f"{key} must be false.")

    sequence = snapshot.get("sequence")
    if not isinstance(sequence, dict):
        raise SnapshotError("sequence metadata is required.")
    for key in ("name", "sequence_id", "timebase_ticks"):
        _optional_text(sequence.get(key), f"sequence.{key}")
    _optional_number(sequence.get("fps_estimate"), "sequence.fps_estimate", positive=True)
    for key in ("frame_width", "frame_height"):
        value = sequence.get(key)
        if value is not None and (
            not isinstance(value, str) or not value.isdigit() or int(value) <= 0
        ):
            raise SnapshotError(f"sequence.{key} must be a positive integer string or null.")

    video_count, video_incomplete = _validate_tracks(snapshot.get("video_tracks"), "video")
    audio_count, audio_incomplete = _validate_tracks(snapshot.get("audio_tracks"), "audio")
    incomplete = video_incomplete or audio_incomplete or any(sequence.get(key) is None for key in ("name", "sequence_id", "timebase_ticks", "fps_estimate", "frame_width", "frame_height"))
    if sequence.get("fps_estimate") is None or video_count == 0:
        incomplete = True
    return {
        "status": "review_required" if incomplete else "snapshot_valid",
        "command_id": binding["command_id"],
        "receipt_id": binding["receipt_id"],
        "handoff_xml_sha256": digest,
        "video_clip_count": video_count,
        "audio_clip_count": audio_count,
        "incomplete_metadata": incomplete,
    }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: validate_bound_sequence_snapshot.py <snapshot-envelope.json>", file=sys.stderr)
        return 2
    try:
        payload = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        result = validate_bound_snapshot(payload)
    except (OSError, json.JSONDecodeError, SnapshotError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: bound sequence snapshot structure is valid.")
    for key, value in result.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
