"""Build and validate read-only Premiere sequence snapshots bound to a completed import."""
from __future__ import annotations

import json
import math
import re
from typing import Any

SNAPSHOT_SCHEMA = "studio-ai-premiere-sequence-snapshot/1"
BOUND_SCHEMA = "studio-ai-premiere-bound-sequence-snapshot/1"
HEX32 = re.compile(r"^[0-9a-f]{32}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class PremiereQcError(ValueError):
    """Raised when a sequence snapshot cannot be safely bound to an import."""


def validate_read_only_snapshot(snapshot: Any) -> dict[str, Any]:
    """Validate a standalone, read-only Premiere snapshot for local analysis."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SNAPSHOT_SCHEMA:
        raise PremiereQcError("Unsupported Premiere sequence snapshot schema.")
    if snapshot.get("status") != "read" or snapshot.get("read_only") is not True:
        raise PremiereQcError("Only a readable, explicitly read-only snapshot is accepted.")
    if snapshot.get("project_modified") is not False or snapshot.get("source_media_modified") is not False:
        raise PremiereQcError("Snapshot must confirm that project and source media were not modified.")
    if not isinstance(snapshot.get("sequence"), dict):
        raise PremiereQcError("Sequence metadata must be an object.")
    for key in ("video_tracks", "audio_tracks"):
        tracks = snapshot.get(key)
        if not isinstance(tracks, list):
            raise PremiereQcError(f"{key} must be a list.")
        seen: set[int] = set()
        for track in tracks:
            if not isinstance(track, dict):
                raise PremiereQcError("Track entries must be objects.")
            index = track.get("index")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index in seen:
                raise PremiereQcError(f"{key} contains an invalid or duplicate track index.")
            seen.add(index)
            clips = track.get("clips")
            if not isinstance(clips, list) or track.get("clip_count") != len(clips):
                raise PremiereQcError(f"{key} clip_count does not match its clips.")
            for clip in clips:
                if not isinstance(clip, dict):
                    raise PremiereQcError("Clip entries must be objects.")
                for field in ("start_seconds", "end_seconds", "in_seconds", "out_seconds"):
                    value = clip.get(field)
                    if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0):
                        raise PremiereQcError(f"Clip {field} must be a finite non-negative number or null.")
                start, end = clip.get("start_seconds"), clip.get("end_seconds")
                source_in, source_out = clip.get("in_seconds"), clip.get("out_seconds")
                if start is not None and end is not None and end < start:
                    raise PremiereQcError("Clip end precedes its start.")
                if source_in is not None and source_out is not None and source_out < source_in:
                    raise PremiereQcError("Clip out-point precedes its in-point.")
                if clip.get("media_path") is not None and not isinstance(clip.get("media_path"), str):
                    raise PremiereQcError("Clip media_path must be text or null.")
    try:
        encoded = json.dumps(snapshot, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise PremiereQcError("Snapshot must contain only finite JSON data.") from exc
    if len(encoded) > 2 * 1024 * 1024:
        raise PremiereQcError("Premiere snapshot exceeds the 2 MB safety limit.")
    return json.loads(encoded.decode("utf-8"))

def bind_sequence_snapshot(
    *, command: dict[str, Any], receipt: dict[str, Any], snapshot: Any
) -> dict[str, Any]:
    command_id = command.get("id")
    receipt_id = command.get("receipt_id")
    if not isinstance(command_id, str) or not HEX32.fullmatch(command_id):
        raise PremiereQcError("Invalid import command ID.")
    if not isinstance(receipt_id, str) or not HEX32.fullmatch(receipt_id):
        raise PremiereQcError("Invalid preflight receipt ID.")
    if (
        receipt.get("receipt_id") != receipt_id
        or receipt.get("command_id") != command_id
    ):
        raise PremiereQcError("Import command and preflight receipt do not match.")
    if receipt.get("status") != "import_queued" or receipt.get("confirmed") is not True:
        raise PremiereQcError("Preflight receipt is not confirmed.")
    digest = receipt.get("xml_sha256")
    if not isinstance(digest, str) or not SHA256.fullmatch(digest):
        raise PremiereQcError("Preflight receipt has no valid XML SHA-256.")

    if not isinstance(snapshot, dict) or snapshot.get("schema") != SNAPSHOT_SCHEMA:
        raise PremiereQcError("Unsupported Premiere sequence snapshot schema.")
    if snapshot.get("status") != "read" or snapshot.get("read_only") is not True:
        raise PremiereQcError("Only a readable, explicitly read-only snapshot is accepted.")
    if (
        snapshot.get("project_modified") is not False
        or snapshot.get("source_media_modified") is not False
    ):
        raise PremiereQcError(
            "Snapshot must confirm that project and source media were not modified."
        )

    sequence = snapshot.get("sequence")
    if not isinstance(sequence, dict):
        raise PremiereQcError("Sequence metadata must be an object.")
    incomplete = any(
        sequence.get(key) is None
        for key in (
            "name",
            "sequence_id",
            "timebase_ticks",
            "fps_estimate",
            "frame_width",
            "frame_height",
        )
    )
    fps = sequence.get("fps_estimate")
    if fps is not None and (
        isinstance(fps, bool)
        or not isinstance(fps, (int, float))
        or not math.isfinite(fps)
        or fps <= 0
    ):
        raise PremiereQcError("Sequence FPS must be a positive finite number or null.")
    for key in ("video_tracks", "audio_tracks"):
        tracks = snapshot.get(key)
        if not isinstance(tracks, list):
            raise PremiereQcError(f"{key} must be a list.")
        seen: set[int] = set()
        for track in tracks:
            if not isinstance(track, dict):
                raise PremiereQcError("Track entries must be objects.")
            index = track.get("index")
            if isinstance(index, bool) or not isinstance(index, int) or index < 0 or index in seen:
                raise PremiereQcError(f"{key} contains an invalid or duplicate track index.")
            seen.add(index)
            clips = track.get("clips")
            if not isinstance(clips, list) or track.get("clip_count") != len(clips):
                raise PremiereQcError(f"{key} clip_count does not match its clips.")
            if track.get("read_error"):
                incomplete = True
            for clip in clips:
                if not isinstance(clip, dict):
                    raise PremiereQcError("Clip entries must be objects.")
                for field in ("start_seconds", "end_seconds", "in_seconds", "out_seconds"):
                    value = clip.get(field)
                    if value is None:
                        incomplete = True
                    elif (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not math.isfinite(value)
                        or value < 0
                    ):
                        raise PremiereQcError(
                            f"Clip {field} must be a finite non-negative number or null."
                        )
                start, end = clip.get("start_seconds"), clip.get("end_seconds")
                source_in, source_out = clip.get("in_seconds"), clip.get("out_seconds")
                if start is not None and end is not None and end < start:
                    raise PremiereQcError("Clip end precedes its start.")
                if source_in is not None and source_out is not None and source_out < source_in:
                    raise PremiereQcError("Clip out-point precedes its in-point.")
                path = clip.get("media_path")
                if path is None:
                    incomplete = True
                elif not isinstance(path, str):
                    raise PremiereQcError("Clip media_path must be text or null.")
    if not snapshot.get("video_tracks") or not any(
        track.get("clip_count", 0) for track in snapshot["video_tracks"]
    ):
        incomplete = True

    return {
        "schema": BOUND_SCHEMA,
        "import_binding": {
            "state": "completed",
            "command_id": command_id,
            "receipt_id": receipt_id,
            "handoff_xml_sha256": digest,
        },
        "snapshot": snapshot,
        "status": "review_required" if incomplete else "snapshot_valid",
    }
