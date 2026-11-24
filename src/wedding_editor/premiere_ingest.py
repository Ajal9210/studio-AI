"""Create a narrowly scoped local media index from a read-only Premiere snapshot."""

from __future__ import annotations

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


def build_premiere_media_index(
    snapshot: Any,
    *,
    config: AppConfig,
) -> tuple[Path, ProtectionPolicy, dict[str, int]]:
    """Index only media referenced by the active Premiere sequence.

    No user-selected media directory is required. All referenced media must be
    online, local files under one common non-root directory. Cross-volume
    projects are rejected explicitly rather than broadening SOURCE access.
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

    try:
        common_root_text = os.path.commonpath([str(path.parent) for path in paths.values()])
    except ValueError as exc:
        raise MediaError(
            "Premiere sequence references media on different volumes.",
            hint=(
                "Cross-volume ingest requires multi-root media-index support; "
                "source folders were not broadened."
            ),
        ) from exc
    source_root = Path(common_root_text).resolve(strict=True)
    if source_root.parent == source_root or source_root == Path(source_root.anchor):
        raise MediaError(
            "Premiere media has no safe common folder below the volume root.",
            hint="Move or consolidate the referenced media under one project media folder.",
        )

    if config.output_root is None:
        raise MediaError("Studio AI output_root is not configured.")
    if config.tools_dir is None:
        raise MediaError("Pinned FFmpeg tools are not configured; media probing cannot run safely.")

    try:
        policy = build_policy(
            sources=(source_root,),
            output_root=config.output_root,
            tools_dir=config.tools_dir,
        )
    except (OSError, ValueError) as exc:
        raise MediaError(
            "Could not create a safe SOURCE/OUTPUT/TOOLS policy.",
            hint=str(exc),
        ) from exc

    ingest_dir = config.output_root / "premiere-ingest"
    index_path = ingest_dir / f"sequence-{uuid.uuid4().hex}.json"
    try:
        counts = create_media_index(
            source_root,
            index_path,
            policy,
            config=config,
            runner=run_tool,
            pinned_loader=load_pinned_tools,
            selected_paths=set(paths.values()),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        raise MediaError(
            "Could not index the media referenced by Premiere.",
            hint=str(exc),
        ) from exc

    if counts["videos"] < 1:
        raise MediaError("Premiere sequence has no supported video media to analyze.")
    return index_path, policy, counts
