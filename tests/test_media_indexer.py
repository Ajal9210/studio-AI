from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from wedding_editor.core.config import AppConfig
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

    counts = create_media_index(source, index_path, policy)

    assert counts == {"videos": 1, "photos": 1, "audio": 1, "total": 3}
    payload = _read_media_index(index_path, policy)
    record = next(item for item in payload["files"] if item["extension"] == ".mp4")
    assert record["relative_path"] == "camera-a/clip.mp4"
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

    from wedding_editor.core.errors import WriteDeniedError

    with pytest.raises(WriteDeniedError):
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



def test_create_media_index_uses_pinned_ffprobe_metadata(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    (source / "clip.mp4").write_bytes(b"clip")
    config = AppConfig(
        project_root=tmp_path,
        source_roots=(source,),
        output_root=output,
        tools_dir=tools,
    )
    policy = build_policy(sources=(source,), output_root=output, tools_dir=tools)
    probe_payload = {
        "format": {
            "filename": str(source / "clip.mp4"),
            "format_name": "mov,mp4",
            "duration": "12.5",
            "size": "4",
            "bit_rate": "1000",
        },
        "streams": [
            {
                "index": 0,
                "codec_type": "video",
                "codec_name": "h264",
                "width": 1920,
                "height": 1080,
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
                "duration": "12.5",
            },
        ],
    }
    calls: list[list[str]] = []

    def fake_runner(_exe, args, **kwargs):
        calls.append(args)
        assert kwargs["input_paths"] == [source / "clip.mp4"]
        return SimpleNamespace(returncode=0, stdout=json.dumps(probe_payload), stderr="")

    index_path = output / "index.json"
    create_media_index(
        source,
        index_path,
        policy,
        config=config,
        runner=fake_runner,
        pinned_loader=lambda _path: object(),
    )

    payload = _read_media_index(index_path, policy)
    record = payload["files"][0]
    assert record["duration_seconds"] == "12.5"
    assert len(record["streams"]) == 2
    assert record["streams"][1]["sample_rate"] == "48000"
    assert calls and calls[0][0] == "-v"



def test_create_media_index_can_be_limited_to_premiere_referenced_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    selected = source / "selected.mp4"
    unrelated = source / "unrelated.mp4"
    selected.write_bytes(b"selected")
    unrelated.write_bytes(b"unrelated")
    policy = build_policy(sources=(source,), output_root=output)

    counts = create_media_index(
        source,
        output / "selected-index.json",
        policy,
        selected_paths={selected},
    )

    payload = _read_media_index(output / "selected-index.json", policy)
    assert counts == {"videos": 1, "photos": 0, "audio": 0, "total": 1}
    assert [item["relative_path"] for item in payload["files"]] == ["selected.mp4"]


def test_create_media_index_rejects_selected_media_outside_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    outside = tmp_path / "outside.mp4"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    outside.write_bytes(b"outside")
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(ValueError, match="inside the approved SOURCE"):
        create_media_index(
            source,
            output / "bad-index.json",
            policy,
            selected_paths={outside},
        )
