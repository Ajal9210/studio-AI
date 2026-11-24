"""Create a narrowly scoped local media index from a read-only Premiere snapshot.

Each approved media root is derived from the exact files referenced by Premiere.
The resulting index keeps an explicit root on every record, so media may span
folders and volumes without granting access to an entire drive.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Any

from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import ProtectionPolicy, build_policy
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.runtime_guard import run_tool
from wedding_editor.gui_media import create_media_index
from wedding_editor.premiere_qc import PremiereQcError, validate_read_only_snapshot


def _safe_roots(paths: list[Path]) -> dict[Path, set[Path]]:
    """Group exact selected files under the narrowest safe existing roots."""
    by_volume: dict[str, list[Path]] = {}
    for path in paths:
        by_volume.setdefault(path.anchor.casefold(), []).append(path)
    grouped: dict[Path, set[Path]] = {}
    for volume_paths in by_volume.values():
        try:
            common = Path(os.path.commonpath([str(path.parent) for path in volume_paths])).resolve(strict=True)
        except (OSError, ValueError):
            common = Path()
        if common != Path() and common != Path(common.anchor) and common.is_dir():
            grouped[common] = set(volume_paths)
        else:
            for path in volume_paths:
                grouped.setdefault(path.parent.resolve(strict=True), set()).add(path)
    return grouped


def build_premiere_media_index(
    snapshot: Any,
    *,
    config: AppConfig,
) -> tuple[Path, ProtectionPolicy, dict[str, int]]:
    """Index only active-sequence media; no media-folder picker is required."""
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
                raise MediaError("Premiere could not read every track.", hint=str(track["read_error"]))
            for clip in track["clips"]:
                clip_total += 1
                raw_path = clip.get("media_path")
                if not isinstance(raw_path, str) or not raw_path.strip():
                    missing.append(str(clip.get("name") or "unnamed clip"))
                    continue
                candidate = Path(raw_path)
                if not candidate.is_absolute() or candidate.is_symlink():
                    raise MediaError("Premiere media reference must be an absolute, non-symlink local path.")
                try:
                    resolved = candidate.resolve(strict=True)
                except OSError as exc:
                    raise MediaError("A Premiere source media file is offline or unavailable.", hint=f"{raw_path}: {exc}") from exc
                if not resolved.is_file():
                    raise MediaError("A Premiere media reference is not a regular file.", hint=raw_path)
                paths[str(resolved).casefold()] = resolved

    if missing:
        raise MediaError(
            f"{len(missing)} Premiere clip(s) have no readable source media path.",
            hint="Relink or replace offline media before analysis: " + ", ".join(missing[:8]),
        )
    if clip_total < 1 or not paths:
        raise MediaError("Active Premiere sequence contains no readable media clips.")
    if config.output_root is None or config.tools_dir is None:
        raise MediaError("Studio AI OUTPUT and pinned FFmpeg tools must be configured.")

    roots = _safe_roots(list(paths.values()))
    try:
        policy = build_policy(sources=tuple(roots), output_root=config.output_root, tools_dir=config.tools_dir)
    except (OSError, ValueError) as exc:
        raise MediaError("Could not create a safe SOURCE/OUTPUT/TOOLS policy.", hint=str(exc)) from exc

    ingest_dir = config.output_root / "premiere-ingest"
    index_path = ingest_dir / f"sequence-{uuid.uuid4().hex}.json"
    ingest_dir.mkdir(parents=True, exist_ok=True)
    all_records: list[dict[str, Any]] = []
    counts = {"videos": 0, "photos": 0, "audio": 0, "total": 0}
    temporary_indexes: list[Path] = []
    try:
        for number, (root, selected) in enumerate(sorted(roots.items(), key=lambda item: str(item[0]).casefold())):
            temporary = ingest_dir / f".part-{uuid.uuid4().hex}-{number}.json"
            temporary_indexes.append(temporary)
            part_counts = create_media_index(
                root, temporary, policy, config=config, runner=run_tool,
                pinned_loader=load_pinned_tools, selected_paths=selected,
            )
            payload = json.loads(temporary.read_text(encoding="utf-8"))
            for record in payload["files"]:
                absolute = (root / record["relative_path"]).resolve(strict=True)
                record["source_root"] = str(root)
                record["id"] = hashlib.sha256(str(absolute).casefold().encode("utf-8")).hexdigest()[:20]
                all_records.append(record)
            for key in ("videos", "photos", "audio", "total"):
                counts[key] += int(part_counts.get(key, 0))
        final_payload = {
            "schema": "wedding-media-index/1",
            "created_at": __import__("datetime").datetime.now().astimezone().isoformat(),
            "index_mode": "premiere_multi_root_ffprobe_metadata_only",
            "source_roots": [str(root) for root in roots],
            "content_hashes_generated": False,
            "files": all_records,
        }
        policy.assert_writable(index_path)
        temporary_final = index_path.with_suffix(".tmp")
        temporary_final.write_text(json.dumps(final_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary_final, index_path)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        raise MediaError("Could not index the media referenced by Premiere.", hint=str(exc)) from exc
    finally:
        for temporary in temporary_indexes:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    if counts["videos"] < 1:
        raise MediaError("Premiere sequence has no supported video media to analyze.")
    return index_path, policy, counts
