"""Bridge validated ingest records to the domain MediaFile model."""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import MediaFile

from .timebase import duration_frames_from, normalize_rational


def _video_stream(record: dict[str, Any]) -> dict[str, Any]:
    streams = record.get("streams", [])
    if not isinstance(streams, list):
        raise MediaError("Media index streams must be a list.")
    for stream in streams:
        if isinstance(stream, dict) and stream.get("codec_type") == "video":
            return stream
    raise MediaError(f"Video stream not found: {record.get('relative_path', '<unknown>')}")


def build_media_file(record: dict[str, Any], probe: dict[str, Any] | None = None) -> MediaFile:
    """Create MediaFile from an index record and optional richer ffprobe record."""
    if not isinstance(record, dict):
        raise MediaError("Media index record must be an object.")
    source = probe if probe is not None else record
    stream = _video_stream(source)
    fps_value = stream.get("avg_frame_rate") or stream.get("r_frame_rate")
    if not fps_value or fps_value in {"0/0", "N/A"}:
        raise MediaError(f"Frame rate is missing: {record.get('relative_path')}")
    try:
        fps_num, fps_den = normalize_rational(str(fps_value))
        duration = stream.get("duration")
        if duration in (None, "", "N/A"):
            duration = record.get("duration_seconds")
        duration_frames = duration_frames_from(
            fps_num=fps_num,
            fps_den=fps_den,
            duration_seconds=duration,
            nb_frames=stream.get("nb_frames"),
            time_base=stream.get("time_base"),
            duration_ts=stream.get("duration_ts"),
        )
        width, height = int(stream["width"]), int(stream["height"])
        relative, media_id = str(record["relative_path"]), str(record["id"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise MediaError(
            f"Invalid media metadata: {record.get('relative_path', '<unknown>')}", hint=str(exc)
        ) from exc
    parts = relative.replace("\\", "/").split("/")
    camera = parts[-2] if len(parts) > 1 else "unknown"
    try:
        return MediaFile(
            id=media_id,
            path=relative,
            camera=camera,
            fps_num=fps_num,
            fps_den=fps_den,
            width=width,
            height=height,
            duration_frames=duration_frames,
            sha256=record.get("sha256"),
        )
    except ValidationError as exc:
        raise MediaError(f"Media model validation failed: {relative}", hint=str(exc)) from exc
