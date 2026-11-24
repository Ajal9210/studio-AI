from __future__ import annotations

from pathlib import Path

import pytest

from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.premiere_ingest import build_premiere_media_index
from wedding_editor.premiere_qc import SNAPSHOT_SCHEMA


def _snapshot(*paths: Path) -> dict:
    clips = [
        {
            "name": path.name,
            "start_seconds": 0,
            "end_seconds": 1,
            "in_seconds": 0,
            "out_seconds": 1,
            "media_name": path.name,
            "media_path": str(path),
        }
        for path in paths
    ]
    return {
        "schema": SNAPSHOT_SCHEMA,
        "status": "read",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "sequence": {"name": "Premiere source sequence"},
        "video_tracks": [{"index": 0, "clip_count": len(clips), "clips": clips}],
        "audio_tracks": [],
    }


def test_premiere_ingest_indexes_only_active_sequence_media(tmp_path: Path, monkeypatch) -> None:
    import json
    import wedding_editor.premiere_ingest as ingest

    source = tmp_path / "project-media"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    clip_a = source / "cam-a" / "a.mp4"
    clip_b = source / "cam-b" / "b.mov"
    unrelated = source / "unrelated.mp4"
    clip_a.parent.mkdir()
    clip_b.parent.mkdir()
    clip_a.write_bytes(b"a")
    clip_b.write_bytes(b"b")
    unrelated.write_bytes(b"not-in-sequence")
    config = AppConfig(project_root=tmp_path, tools_dir=tools, source_roots=(), output_root=output)
    captured: dict[str, object] = {}

    def fake_write_index(paths, *, index_path, config, policy):
        captured["paths"] = set(paths)
        captured["policy"] = policy
        captured["index_path"] = index_path
        payload = {
            "schema": "wedding-media-index/1",
            "source_roots": [str(path.parent) for path in paths],
            "files": [
                {
                    "id": path.name,
                    "relative_path": path.name,
                    "source_path": str(path),
                    "extension": path.suffix,
                    "size_bytes": path.stat().st_size,
                    "mtime_ns": path.stat().st_mtime_ns,
                    "duration_seconds": 1,
                    "streams": [{"codec_type": "video"}],
                }
                for path in paths
            ],
        }
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(payload), encoding="utf-8")
        return {"videos": 2, "photos": 0, "audio": 0, "total": 2}

    monkeypatch.setattr(ingest, "_write_premiere_multi_root_index", fake_write_index)
    index, policy, counts = build_premiere_media_index(_snapshot(clip_a, clip_b), config=config)

    assert counts["videos"] == 2
    assert captured["paths"] == {clip_a, clip_b}
    assert policy.role_of(clip_a) is not None
    assert policy.role_of(clip_b) is not None
    assert policy.role_of(unrelated) is None
    payload = json.loads(index.read_text(encoding="utf-8"))
    assert len(payload["source_roots"]) == 2
    assert {Path(item["source_path"]) for item in payload["files"]} == {clip_a.resolve(), clip_b.resolve()}
    assert index.parent == output / "premiere-ingest"


def test_premiere_ingest_rejects_offline_media_and_unreadable_clips(tmp_path: Path) -> None:
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    output.mkdir()
    tools.mkdir()
    config = AppConfig(project_root=tmp_path, tools_dir=tools, output_root=output)
    missing = tmp_path / "missing.mp4"
    with pytest.raises(MediaError, match="offline or unavailable"):
        build_premiere_media_index(_snapshot(missing), config=config)

    snapshot = _snapshot()
    snapshot["video_tracks"][0]["clips"] = [{
        "name": "nested sequence", "start_seconds": 0, "end_seconds": 1,
        "in_seconds": 0, "out_seconds": 1, "media_name": "nested", "media_path": None,
    }]
    snapshot["video_tracks"][0]["clip_count"] = 1
    with pytest.raises(MediaError, match="no readable source media path"):
        build_premiere_media_index(snapshot, config=config)


def test_premiere_ingest_rejects_source_output_overlap(tmp_path: Path) -> None:
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    output.mkdir()
    tools.mkdir()
    clip = output / "clip.mp4"
    clip.write_bytes(b"media")
    config = AppConfig(project_root=tmp_path, tools_dir=tools, output_root=output)
    with pytest.raises(MediaError, match="safe multi-root SOURCE/OUTPUT/TOOLS policy"):
        build_premiere_media_index(_snapshot(clip), config=config)

def test_premiere_ingest_supports_multiple_narrow_source_roots(tmp_path: Path, monkeypatch) -> None:
    import json
    import wedding_editor.premiere_ingest as ingest

    output = tmp_path / "output"
    tools = tmp_path / "tools"
    first = tmp_path / "camera-a" / "a.mp4"
    second = tmp_path / "camera-b" / "b.mp4"
    output.mkdir()
    tools.mkdir()
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    config = AppConfig(project_root=tmp_path, tools_dir=tools, output_root=output)
    captured: dict[str, object] = {}

    def fake_write_index(paths, *, index_path, config, policy):
        captured["paths"] = set(paths)
        payload = {
            "schema": "wedding-media-index/1",
            "source_roots": [str(path.parent) for path in paths],
            "files": [
                {
                    "id": path.name,
                    "relative_path": path.name,
                    "source_path": str(path),
                    "extension": path.suffix,
                    "size_bytes": path.stat().st_size,
                    "mtime_ns": path.stat().st_mtime_ns,
                    "duration_seconds": 1,
                    "streams": [{"codec_type": "video"}],
                }
                for path in paths
            ],
        }
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(payload), encoding="utf-8")
        return {"videos": 2, "photos": 0, "audio": 0, "total": 2}

    monkeypatch.setattr(ingest, "_write_premiere_multi_root_index", fake_write_index)
    index, policy, counts = build_premiere_media_index(_snapshot(first, second), config=config)
    payload = json.loads(index.read_text(encoding="utf-8"))

    assert counts["videos"] == 2
    assert captured["paths"] == {first, second}
    assert len(policy.sources) == 2
    assert len(payload["source_roots"]) == 2
    assert {Path(item["source_path"]) for item in payload["files"]} == {first.resolve(), second.resolve()}
    assert policy.role_of(first) is not None
    assert policy.role_of(second) is not None
    assert policy.role_of(output) is not None
