from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.core.policy import build_policy
from wedding_editor.gui_media import (
    _read_media_index,
    _resolve_indexed_source,
    create_media_index,
)


def test_create_media_index_discovers_files_without_touching_originals(tmp_path: Path) -> None:
    source = tmp_path / "source"
    nested = source / "camera-a"
    output = tmp_path / "output"
    nested.mkdir(parents=True)
    output.mkdir()
    video = nested / "clip.mp4"
    photo = source / "still.jpg"
    audio = source / "voice.wav"
    video.write_bytes(b"original-video")
    photo.write_bytes(b"original-photo")
    audio.write_bytes(b"original-audio")
    before = {path: path.read_bytes() for path in (video, photo, audio)}
    policy = build_policy(sources=(source,), output_root=output)
    index_path = output / "media-indexes" / "test-index.json"

    counts = create_media_index(nested, index_path, policy)

    assert counts == {"videos": 1, "photos": 0, "audio": 0, "total": 1}
    payload = _read_media_index(index_path, policy)
    record = payload["files"][0]
    assert record["relative_path"] == "clip.mp4"
    assert record["size_bytes"] == len(b"original-video")
    assert _resolve_indexed_source(payload, record, policy) == video
    assert {path: path.read_bytes() for path in before} == before
    assert photo.read_bytes() == b"original-photo"
    assert audio.read_bytes() == b"original-audio"


def test_create_media_index_rejects_output_inside_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    output = tmp_path / "output"
    output.mkdir()
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(Exception):
        create_media_index(source, source / "index.json", policy)


def test_create_media_index_never_overwrites_existing_index(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    (source / "clip.mp4").write_bytes(b"clip")
    index_path = output / "index.json"
    index_path.write_text("keep", encoding="utf-8")
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(FileExistsError):
        create_media_index(source, index_path, policy)

    assert index_path.read_text(encoding="utf-8") == "keep"
