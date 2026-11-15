"""Convert a verified constant-offset Sync Map into a multi-track Timeline V3.

Metadata-only: no source files are inspected, no XML is written, and Premiere
is not contacted. Drift compensation and variable-offset segments are rejected.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from wedding_editor.core.errors import MediaError
from wedding_editor.core.safe_io import SafeWriter, sha256_file
from wedding_editor.core.timeline_v3 import (
    TimelineSequence,
    TimelineTrack,
    TimelineV3,
    VideoClip,
    VideoRole,
)

from .sync_map import validate_verified_sync_map
from .timeline_v3_xml_exporter import build_fcp7_xml_v3


def build_multicam_timeline(
    sync_map: Mapping[str, Any],
    *,
    source_root: str | Path,
    camera_metadata: Mapping[str, Mapping[str, Any]],
    sequence_width: int = 1920,
    sequence_height: int = 1080,
    audio_sample_rate: int = 48000,
) -> tuple[TimelineV3, dict[str, Path], dict[str, Any]]:
    """Build one video lane per camera from a verified constant-offset map.

    camera_metadata entries require media_id, relative_path, duration_frames,
    fps_num and fps_den. The relative path must match the Sync Map identity.
    Source frame rate must equal sequence frame rate for now.
    """
    verified = validate_verified_sync_map(sync_map)
    root = Path(source_root)
    if not root.is_absolute():
        raise MediaError("Multicam source root must be absolute.")
    fps_num = verified["sequence_timebase"]["fps_num"]
    fps_den = verified["sequence_timebase"]["fps_den"]
    cameras = verified["cameras"]
    reference_id = verified["reference_camera"]
    if set(camera_metadata) != {item["camera_id"] for item in cameras}:
        raise MediaError("Camera metadata must match the Sync Map camera set exactly.")

    tracks: list[TimelineTrack] = []
    clips: list[VideoClip] = []
    media_paths: dict[str, Path] = {}
    media_assets: list[dict[str, Any]] = []
    used_media_ids: set[str] = set()

    for index, camera in enumerate(cameras, start=1):
        camera_id = camera["camera_id"]
        metadata = camera_metadata[camera_id]
        media_id = metadata.get("media_id")
        relative_path = metadata.get("relative_path")
        duration = metadata.get("duration_frames")
        source_num = metadata.get("fps_num")
        source_den = metadata.get("fps_den")
        identity = camera["source"]
        if not isinstance(media_id, str) or not media_id.strip() or media_id in used_media_ids:
            raise MediaError(f"{camera_id}: media_id must be unique and non-empty.")
        used_media_ids.add(media_id)
        if relative_path != identity["relative_path"]:
            raise MediaError(f"{camera_id}: media path differs from verified source identity.")
        if (
            isinstance(duration, bool)
            or not isinstance(duration, int)
            or duration <= 0
            or isinstance(source_num, bool)
            or not isinstance(source_num, int)
            or source_num <= 0
            or isinstance(source_den, bool)
            or not isinstance(source_den, int)
            or source_den <= 0
        ):
            raise MediaError(f"{camera_id}: duration and source frame rate metadata are invalid.")
        if (source_num, source_den) != (fps_num, fps_den):
            raise MediaError(f"{camera_id}: mixed source/sequence frame rates are not supported.")
        if abs(float(camera["drift_ppm"] or 0.0)) > 1e-9:
            raise MediaError(
                f"{camera_id}: non-zero clock drift requires retiming and cannot be flattened."
            )
        offset = camera["offset_frames"]
        segment_offsets = {segment["offset_frames"] for segment in camera["segments"]}
        if segment_offsets != {offset}:
            raise MediaError(f"{camera_id}: variable segment offsets require retiming.")
        source_in = max(0, -offset)
        record_in = max(0, offset)
        if source_in >= duration:
            raise MediaError(f"{camera_id}: sync offset removes the entire source clip.")
        record_duration = duration - source_in
        record_out = record_in + record_duration
        track_id = f"video-{index}"
        role: VideoRole = "MAIN_VIDEO" if camera_id == reference_id else "BROLL"
        tracks.append(
            TimelineTrack(
                track_id=track_id,
                media_type="VIDEO",
                role=role,
                index=index,
                name=f"{camera_id} ({'Reference' if role == 'MAIN_VIDEO' else 'Camera'})",
            )
        )
        clips.append(
            VideoClip(
                clip_id=f"clip-{index}",
                track_id=track_id,
                media_id=media_id,
                source_in_frames=source_in,
                source_out_frames=duration,
                source_duration_frames=duration,
                source_fps_num=source_num,
                source_fps_den=source_den,
                record_in_frames=record_in,
                record_out_frames=record_out,
            )
        )
        media_paths[media_id] = root / Path(relative_path)
        media_assets.append(
            {
                "media_id": media_id,
                "media_ref": relative_path,
                "media_type": "video",
                "duration_frames": duration,
                "fps_num": source_num,
                "fps_den": source_den,
                "sha256": identity["sha256"],
                "size_bytes": identity["size_bytes"],
                "audio_streams": [],
            }
        )

    timeline = TimelineV3(
        sequence=TimelineSequence(
            fps_num=fps_num,
            fps_den=fps_den,
            width=sequence_width,
            height=sequence_height,
            audio_sample_rate=audio_sample_rate,
        ),
        tracks=tuple(tracks),
        clips=tuple(clips),
    )
    manifest = {"schema": "ai-editor-media-manifest/1", "media": media_assets}
    return timeline, media_paths, manifest


__all__ = [
    "build_multicam_timeline",
    "build_verified_multicam_xml",
    "export_verified_multicam_handoff",
    "export_verified_multicam_xml",
]


def build_verified_multicam_xml(
    sync_map: Mapping[str, Any],
    *,
    source_root: str | Path,
    camera_metadata: Mapping[str, Mapping[str, Any]],
    sequence_name: str = "Studio AI Multicam",
    sequence_width: int = 1920,
    sequence_height: int = 1080,
    audio_sample_rate: int = 48000,
) -> str:
    """Build FCP7 XML only after before/after source size and SHA-256 checks.

    Source media is opened read-only for hashing. No XML file is written and no
    Premiere command is sent; the returned XML string is ready for a later
    SafeWriter OUTPUT-only step after explicit user confirmation.
    """
    root = Path(source_root).resolve(strict=True)
    if not root.is_dir():
        raise MediaError("Multicam source root must be a directory.")
    verified = validate_verified_sync_map(sync_map)
    timeline, media_paths, media_manifest = build_multicam_timeline(
        verified,
        source_root=root,
        camera_metadata=camera_metadata,
        sequence_width=sequence_width,
        sequence_height=sequence_height,
        audio_sample_rate=audio_sample_rate,
    )

    expected: dict[str, tuple[int, str]] = {}
    resolved_paths: dict[str, Path] = {}
    for camera in verified["cameras"]:
        camera_id = camera["camera_id"]
        metadata = camera_metadata[camera_id]
        media_id = metadata["media_id"]
        relative = Path(camera["source"]["relative_path"])
        source = (root / relative).resolve(strict=True)
        if not source.is_relative_to(root) or not source.is_file():
            raise MediaError(f"{camera_id}: source is outside the approved root or not a file.")
        expected[media_id] = (camera["source"]["size_bytes"], camera["source"]["sha256"])
        resolved_paths[media_id] = source

    def assert_sources_unchanged() -> None:
        for media_id, source in resolved_paths.items():
            expected_size, expected_hash = expected[media_id]
            try:
                actual_size = source.stat().st_size
                actual_hash = sha256_file(source)
            except OSError as exc:
                raise MediaError(f"Source could not be verified: {source.name}") from exc
            if actual_size != expected_size or actual_hash != expected_hash:
                raise MediaError(f"Source identity changed or differs from Sync Map: {source.name}")

    assert_sources_unchanged()
    xml_text = build_fcp7_xml_v3(
        timeline,
        media_paths,
        media_manifest=media_manifest,
        sequence_name=sequence_name,
    )
    assert_sources_unchanged()
    return xml_text


def export_verified_multicam_xml(
    sync_map: Mapping[str, Any],
    *,
    source_root: str | Path,
    output_root: str | Path,
    output_relative_path: str | Path,
    camera_metadata: Mapping[str, Mapping[str, Any]],
    sequence_name: str = "Studio AI Multicam",
) -> Path:
    """Write verified XML through SafeWriter, output-root only, no clobber.

    The caller must choose a dedicated output directory. Existing files are
    never overwritten. Source media is read-only and hash-checked before and
    after serialization. This function does not launch Premiere or Bridge.
    """
    output = Path(output_root).resolve()
    source = Path(source_root).resolve(strict=True)
    if output == source or output.is_relative_to(source) or source.is_relative_to(output):
        raise MediaError("Source and output roots must be separate directories.")
    writer = SafeWriter(output)
    writer.ensure_root()
    xml_text = build_verified_multicam_xml(
        sync_map,
        source_root=source,
        camera_metadata=camera_metadata,
        sequence_name=sequence_name,
    )
    return writer.write_text(output_relative_path, xml_text, overwrite=False)


def export_verified_multicam_handoff(
    sync_map: Mapping[str, Any],
    *,
    source_root: str | Path,
    output_root: str | Path,
    package_relative_path: str | Path,
    camera_metadata: Mapping[str, Mapping[str, Any]],
    sequence_name: str = "Studio AI Multicam",
) -> dict[str, Path]:
    """Create an OUTPUT-only XML + integrity manifest package.

    The package is a review artifact, not an import command. Premiere import
    always remains a separate explicit user action. Both files are written
    through SafeWriter with overwrite disabled; an interrupted package fails
    manifest validation and must not be imported.
    """
    import hashlib
    import json

    output = Path(output_root).resolve()
    source = Path(source_root).resolve(strict=True)
    if output == source or output.is_relative_to(source) or source.is_relative_to(output):
        raise MediaError("Source and output roots must be separate directories.")

    verified = validate_verified_sync_map(sync_map)
    xml_text = build_verified_multicam_xml(
        verified,
        source_root=source,
        camera_metadata=camera_metadata,
        sequence_name=sequence_name,
    )
    sync_bytes = json.dumps(
        verified, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    media_entries = []
    for camera in verified["cameras"]:
        camera_id = camera["camera_id"]
        identity = camera["source"]
        media_entries.append(
            {
                "camera_id": camera_id,
                "media_id": camera_metadata[camera_id]["media_id"],
                "relative_path": identity["relative_path"],
                "size_bytes": identity["size_bytes"],
                "sha256": identity["sha256"],
            }
        )
    manifest = {
        "schema": "studio-ai-premiere-handoff/1",
        "status": "ready_for_user_review",
        "source_policy": "read_only",
        "automatic_import": False,
        "import_requires_user_confirmation": True,
        "sequence_name": sequence_name,
        "sync_map_sha256": hashlib.sha256(sync_bytes).hexdigest(),
        "xml_file": "timeline.xml",
        "xml_sha256": hashlib.sha256(xml_text.encode("utf-8")).hexdigest(),
        "media": media_entries,
    }

    output_writer = SafeWriter(output)
    output_writer.ensure_root()
    package_path = output_writer.ensure_dir(package_relative_path)
    package_writer = SafeWriter(package_path)
    package_writer.ensure_root()
    xml_path = package_writer.write_text("timeline.xml", xml_text, overwrite=False)
    manifest_path = package_writer.write_json("handoff.json", manifest, overwrite=False)
    return {"package": package_path, "xml": xml_path, "manifest": manifest_path}
