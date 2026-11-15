"""Fail-closed validation for verified Multicam Sync hand-off payloads.

This module validates data only. It does not read source media, write XML, or
communicate with Premiere. Positive offsets mean a camera starts later.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from wedding_editor.core.errors import MediaError

SYNC_MAP_SCHEMA = "studio-ai-verified-sync-map/1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DRIFT_STATES = {"estimated", "reference"}
_SEGMENT_STATES = {"ok"}


def _require_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise MediaError(f"Sync map field '{field}' must be an object.")
    return value


def _finite_number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MediaError(f"Sync map field '{field}' must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise MediaError(f"Sync map field '{field}' must be finite.")
    return result


def validate_verified_sync_map(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and copy a verified sync map; reject uncertain or unsafe data."""
    data = _require_mapping(payload, "root")
    if data.get("schema") != SYNC_MAP_SCHEMA:
        raise MediaError("Unsupported verified sync-map schema.")
    if data.get("status") != "verified":
        raise MediaError("Sync map is not verified; manual review is required.")
    if data.get("source_policy") != "read_only":
        raise MediaError("Sync map must declare source_policy=read_only.")
    if data.get("automatic_timeline_alignment") is not False:
        raise MediaError("Automatic timeline alignment must remain disabled.")

    timebase = _require_mapping(data.get("sequence_timebase"), "sequence_timebase")
    fps_num = timebase.get("fps_num")
    fps_den = timebase.get("fps_den")
    if (
        isinstance(fps_num, bool)
        or not isinstance(fps_num, int)
        or fps_num <= 0
        or isinstance(fps_den, bool)
        or not isinstance(fps_den, int)
        or fps_den <= 0
    ):
        raise MediaError("Sequence FPS must be a positive rational timebase.")

    raw_cameras = data.get("cameras")
    if not isinstance(raw_cameras, list) or not 2 <= len(raw_cameras) <= 3:
        raise MediaError("Verified sync map must contain two or three cameras.")
    reference_id = data.get("reference_camera")
    if not isinstance(reference_id, str) or not reference_id.strip():
        raise MediaError("Reference camera ID is required.")

    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    reference_count = 0
    for index, raw_camera in enumerate(raw_cameras):
        camera = _require_mapping(raw_camera, f"cameras[{index}]")
        camera_id = camera.get("camera_id")
        if not isinstance(camera_id, str) or not camera_id.strip():
            raise MediaError(f"Camera {index} has an invalid ID.")
        if camera_id in seen:
            raise MediaError(f"Duplicate camera ID: {camera_id}.")
        seen.add(camera_id)

        source = _require_mapping(camera.get("source"), f"{camera_id}.source")
        relative_path = source.get("relative_path")
        size_bytes = source.get("size_bytes")
        digest = source.get("sha256")
        if (
            not isinstance(relative_path, str)
            or not relative_path.strip()
            or relative_path.startswith(("/", "\\"))
            or re.match(r"^[A-Za-z]:", relative_path)
            or ".." in relative_path.replace("\\", "/").split("/")
        ):
            raise MediaError(f"{camera_id}: source path must be relative and traversal-free.")
        if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 0:
            raise MediaError(f"{camera_id}: source size must be a non-negative integer.")
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise MediaError(f"{camera_id}: source SHA-256 is invalid.")

        offset_frames = camera.get("offset_frames")
        if isinstance(offset_frames, bool) or not isinstance(offset_frames, int):
            raise MediaError(f"{camera_id}: offset_frames must be an integer.")
        confidence = _finite_number(camera.get("confidence_db"), f"{camera_id}.confidence_db")
        drift = camera.get("drift_ppm")
        if drift is not None:
            drift = _finite_number(drift, f"{camera_id}.drift_ppm")
        drift_status = camera.get("drift_status")
        if drift_status not in _DRIFT_STATES:
            raise MediaError(f"{camera_id}: drift is not verified.")
        segments = camera.get("segments")
        if not isinstance(segments, list) or not segments:
            raise MediaError(f"{camera_id}: at least one verified segment is required.")
        clean_segments: list[dict[str, Any]] = []
        for segment_index, raw_segment in enumerate(segments):
            segment = _require_mapping(raw_segment, f"{camera_id}.segments[{segment_index}]")
            start_frame = segment.get("reference_start_frame")
            segment_offset = segment.get("offset_frames")
            if (
                isinstance(start_frame, bool)
                or not isinstance(start_frame, int)
                or start_frame < 0
                or isinstance(segment_offset, bool)
                or not isinstance(segment_offset, int)
            ):
                raise MediaError(f"{camera_id}: segment frame positions must be valid integers.")
            segment_confidence = _finite_number(
                segment.get("confidence_db"), f"{camera_id}.segments[{segment_index}].confidence_db"
            )
            if segment.get("status") not in _SEGMENT_STATES:
                raise MediaError(f"{camera_id}: uncertain segment blocks verified export.")
            clean_segments.append(
                {
                    "reference_start_frame": start_frame,
                    "offset_frames": segment_offset,
                    "confidence_db": segment_confidence,
                    "status": "ok",
                }
            )

        uncertain = camera.get("uncertain_ranges", [])
        if not isinstance(uncertain, list) or uncertain:
            raise MediaError(f"{camera_id}: unresolved uncertain ranges block export.")

        if camera_id == reference_id:
            reference_count += 1
            if offset_frames != 0 or drift not in (None, 0.0) or drift_status != "reference":
                raise MediaError(
                    "Reference camera must have zero offset and reference drift status."
                )
        elif drift is None or drift_status != "estimated":
            raise MediaError(f"{camera_id}: a verified drift estimate is required.")

        normalized.append(
            {
                "camera_id": camera_id,
                "source": {
                    "relative_path": relative_path.replace("\\", "/"),
                    "size_bytes": size_bytes,
                    "sha256": digest,
                },
                "offset_frames": offset_frames,
                "drift_ppm": drift,
                "confidence_db": confidence,
                "drift_status": drift_status,
                "segments": clean_segments,
                "uncertain_ranges": [],
            }
        )

    if reference_count != 1 or reference_id not in seen:
        raise MediaError("Sync map must contain exactly one declared reference camera.")
    return {
        "schema": SYNC_MAP_SCHEMA,
        "status": "verified",
        "sequence_timebase": {"fps_num": fps_num, "fps_den": fps_den},
        "reference_camera": reference_id,
        "source_policy": "read_only",
        "automatic_timeline_alignment": False,
        "cameras": normalized,
    }


__all__ = ["SYNC_MAP_SCHEMA", "validate_verified_sync_map"]
