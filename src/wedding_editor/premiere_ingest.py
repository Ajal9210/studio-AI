"""Create a narrowly scoped, multi-root local media index from Premiere."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy, build_policy
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.runtime_guard import run_tool
from wedding_editor.premiere_qc import PremiereQcError, validate_read_only_snapshot

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
SUPPORTED_EXTENSIONS = VIDEO_EXTENSIONS | PHOTO_EXTENSIONS | AUDIO_EXTENSIONS


def _write_premiere_multi_root_index(
    paths: list[Path],
    *,
    index_path: Path,
    config: AppConfig,
    policy: ProtectionPolicy,
) -> dict[str, int]:
    """Probe only the exact Premiere-referenced files, never scan source folders."""
    tools_dir = config.ffmpeg_dir.resolve(strict=True)
    if policy.tools_dir != tools_dir:
        raise MediaError("Pinned FFprobe folder does not match the protected TOOLS policy.")
    pinned = load_pinned_tools(tools_dir)
    pinned.verify()
    records: list[dict[str, Any]] = []
    counts = {"videos": 0, "photos": 0, "audio": 0}
    root_labels: dict[Path, str] = {}
    for path in paths:
        root = path.parent.resolve(strict=True)
        if policy.role_of(root) is not PathRole.SOURCE or policy.role_of(path) is not PathRole.SOURCE:
            raise MediaError("Premiere media path is outside approved local SOURCE roots.")
        if path.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            raise MediaError(f"Unsupported Premiere media type: {path.suffix}")
        label = root_labels.setdefault(root, f"root-{len(root_labels) + 1:03d}")
        stat = path.stat()
        display_path = f"{label}/{root.name}/{path.name}"
        probe = run_tool(
            config.ffprobe_exe,
            [
                "-v", "error",
                "-show_entries",
                "format=filename,format_name,duration,size,bit_rate:"
                "stream=index,codec_type,codec_name,width,height,pix_fmt,r_frame_rate,"
                "avg_frame_rate,sample_rate,channels,channel_layout,duration,duration_ts,"
                "time_base,start_time,start_pts",
                "-of", "json",
                str(path),
            ],
            tools_dir=tools_dir,
            policy=policy,
            input_paths=[path],
            pinned=pinned,
            timeout=30.0,
        )
        if probe.returncode != 0:
            raise MediaError(
                f"FFprobe media metadata failed for {display_path}.",
                hint=probe.stderr[-1200:],
            )
        try:
            payload = json.loads(probe.stdout)
        except json.JSONDecodeError as exc:
            raise MediaError(f"FFprobe returned invalid JSON for {display_path}.") from exc
        format_data = payload.get("format", {})
        streams = payload.get("streams", [])
        if not isinstance(format_data, dict) or not isinstance(streams, list):
            raise MediaError(f"FFprobe metadata is malformed for {display_path}.")
        identity = hashlib.sha256(str(path).casefold().encode("utf-8")).hexdigest()[:20]
        extension = path.suffix.casefold()
        records.append({
            "id": identity,
            "relative_path": display_path,
            "source_path": str(path),
            "extension": extension,
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "duration_seconds": format_data.get("duration", 0),
            "format_name": format_data.get("format_name"),
            "bit_rate": format_data.get("bit_rate"),
            "streams": [item for item in streams if isinstance(item, dict)],
            "sha256": None,
            "integrity": "metadata_only_not_hashed",
        })
        if extension in VIDEO_EXTENSIONS:
            counts["videos"] += 1
        elif extension in PHOTO_EXTENSIONS:
            counts["photos"] += 1
        else:
            counts["audio"] += 1
    if not records:
        raise MediaError("Premiere sequence contains no supported local media.")
    index_path.parent.mkdir(parents=True, exist_ok=True)
    policy.assert_writable(index_path)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=index_path.parent,
            prefix=".premiere-index-", suffix=".tmp", delete=False,
        ) as handle:
            temporary_name = handle.name
            json.dump({
                "schema": "wedding-media-index/1",
                "created_at": datetime.now().astimezone().isoformat(),
                "source_root": str(paths[0].parent),
                "source_roots": [str(root) for root in root_labels],
                "index_mode": "premiere_multi_root_ffprobe_metadata_only",
                "content_hashes_generated": False,
                "files": records,
            }, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        if index_path.exists():
            raise FileExistsError("Premiere media index already exists; existing file was preserved.")
        os.replace(temporary_name, index_path)
        temporary_name = None
    finally:
        if temporary_name:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
    return {**counts, "total": len(records)}


def build_premiere_media_index(
    snapshot: Any,
    *,
    config: AppConfig,
) -> tuple[Path, ProtectionPolicy, dict[str, int]]:
    """Index only media referenced by the active Premiere sequence.

    Each media parent folder becomes an explicit read-only SOURCE root. Only
    files referenced by the active sequence are probed and written to the index.
    This supports different folders and volumes without scanning entire drives.
    """
    try:
        validated = validate_read_only_snapshot(snapshot)
    except PremiereQcError as exc:
        raise MediaError("Premiere sequence snapshot failed validation.", hint=str(exc)) from exc

    paths: dict[str, Path] = {}
    clip_total = 0
    missing: list[str] = []
    for track_type in ("video_tracks", "audio_tracks"):
        for track in validated[track_type]:
            if track.get("read_error"):
                raise MediaError(
                    "Premiere could not read every track.",
                    hint=str(track["read_error"]),
                )
            for clip in track["clips"]:
                clip_total += 1
                raw_path = clip.get("media_path")
                if not isinstance(raw_path, str) or not raw_path.strip():
                    missing.append(str(clip.get("name") or "unnamed clip"))
                    continue
                candidate = Path(raw_path)
                if not candidate.is_absolute() or candidate.is_symlink():
                    raise MediaError(
                        "Premiere media reference must be an absolute, non-symlink local path."
                    )
                try:
                    resolved = candidate.resolve(strict=True)
                except OSError as exc:
                    raise MediaError(
                        "A Premiere source media file is offline or unavailable.",
                        hint=f"{raw_path}: {exc}",
                    ) from exc
                if not resolved.is_file():
                    raise MediaError(
                        "A Premiere media reference is not a regular file.",
                        hint=raw_path,
                    )
                paths[str(resolved).casefold()] = resolved

    if missing:
        preview = ", ".join(missing[:8])
        raise MediaError(
            f"{len(missing)} Premiere clip(s) have no readable source media path.",
            hint=f"Relink or replace offline/nested media before analysis: {preview}",
        )
    if clip_total < 1 or not paths:
        raise MediaError("Active Premiere sequence contains no readable media clips.")
    if config.output_root is None:
        raise MediaError("Studio AI output_root is not configured.")
    if config.tools_dir is None:
        raise MediaError("Pinned FFmpeg tools are not configured; media probing cannot run safely.")

    ordered_paths = sorted(paths.values(), key=lambda item: str(item).casefold())
    source_roots = tuple(dict.fromkeys(path.parent for path in ordered_paths))
    try:
        policy = build_policy(
            sources=source_roots,
            output_root=config.output_root,
            tools_dir=config.tools_dir,
        )
    except (OSError, ValueError) as exc:
        raise MediaError(
            "Could not create a safe multi-root SOURCE/OUTPUT/TOOLS policy.",
            hint=str(exc),
        ) from exc

    index_path = (
        config.output_root / "premiere-ingest" / f"sequence-{uuid.uuid4().hex}.json"
    )
    try:
        counts = _write_premiere_multi_root_index(
            ordered_paths, index_path=index_path, config=config, policy=policy
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise MediaError(
            "Could not index the media referenced by Premiere.",
            hint=str(exc),
        ) from exc
    if counts["videos"] < 1:
        raise MediaError("Premiere sequence has no supported video media to analyze.")
    return index_path, policy, counts
