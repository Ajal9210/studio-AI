"""Per-media orchestration with resumable, no-clobber shard outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader

from .media_model import build_media_file
from .source_paths import resolve_index_record_path
from .scene_detector import detect_shots
from .scene_params import SceneParams
from .shots_io import ShotsDocument, merge_shards, read_shard, write_shard

_VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}


def run_scene_detection(
    index_path: Path,
    *,
    policy: ProtectionPolicy,
    writer: SafeWriter,
    params: SceneParams,
    limit: int | None = None,
) -> dict[str, Any]:
    """Process indexed video records only; never scans source directories."""
    if policy.role_of(writer.root) is not PathRole.OUTPUT:
        raise MediaError(f"Analysis output root is not approved: {writer.root}")
    index_file = index_path.resolve()
    if policy.role_of(index_file) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise MediaError(f"Index is outside approved roots: {index_path}")
    try:
        index = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MediaError(f"Unable to read media index: {index_file}", hint=str(exc)) from exc
    if not isinstance(index, dict) or index.get("schema") != "wedding-media-index/1":
        raise MediaError("Unsupported media index schema.")
    raw_roots = index.get("source_roots")
    if isinstance(raw_roots, list) and raw_roots:
        roots = [Path(str(value)).resolve(strict=True) for value in raw_roots]
        if any(policy.role_of(root) is not PathRole.SOURCE for root in roots):
            raise MediaError("Index source_roots are not approved sources.")
        source_root = roots[0]
    else:
        source_root = Path(index["source_root"]).resolve()
        if policy.role_of(source_root) is not PathRole.SOURCE:
            raise MediaError("Index source_root is not an approved source.")
    raw_records = index.get("files")
    if not isinstance(raw_records, list):
        raise MediaError("Media index files field must be a list.")
    records = [
        item
        for item in raw_records
        if isinstance(item, dict) and str(item.get("extension", "")).casefold() in _VIDEO_EXTENSIONS
    ]
    if not records:
        raise MediaError("Media index contains no supported video records.")
    if limit is not None:
        if limit <= 0:
            raise ValueError("limit must be positive.")
        records = records[:limit]
    writer.ensure_dir("shots")
    reader = SourceReader(policy)
    completed: list[str] = []
    failed: list[dict[str, str]] = []
    for record in records:
        try:
            media = build_media_file(record)
        except MediaError as exc:
            failed.append({"media_id": str(record.get("id", "unknown")), "error": str(exc)})
            continue
        shard = f"shots/{media.id}.json"
        if writer.exists(shard):
            try:
                read_shard(writer, media.id)
                completed.append(media.id)
            except MediaError:
                failed.append(
                    {"media_id": media.id, "error": "Existing shard invalid; never overwritten."}
                )
            continue
        try:
            source_path = resolve_index_record_path(
                record, source_root=source_root, policy=policy
            )
        except MediaError as exc:
            failed.append({"media_id": media.id, "error": str(exc)})
            continue
        try:
            shots = detect_shots(source_path, media, params, policy=policy, source_reader=reader)
            document = ShotsDocument(
                media_id=media.id,
                relative_path=media.path,
                source_sha256=None,
                fps_num=media.fps_num,
                fps_den=media.fps_den,
                duration_frames=media.duration_frames,
                width=media.width,
                height=media.height,
                detector={
                    "name": "ContentDetector",
                    "params": {
                        "threshold": params.threshold,
                        "min_scene_len": params.min_scene_len,
                        "frame_skip": 0,
                    },
                    "start_in_scene": True,
                },
                library={"scenedetect": "0.7.3", "opencv": "runtime"},
                shots=shots,
            )
            write_shard(writer, document)
            completed.append(media.id)
        except Exception as exc:
            failed.append({"media_id": media.id, "error": str(exc)})
    if not failed and len(completed) == len(records):
        merge_shards(writer, tuple(completed))
    return {"requested": len(records), "completed": len(completed), "failed": failed}
