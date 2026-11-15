from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import wedding_editor.gui as gui
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy


def _preview_fixture(tmp_path: Path) -> tuple[AppConfig, object, Path, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    clip_dir = source / "camera"
    clip_dir.mkdir()
    clip = clip_dir / "clip.mp4"
    clip.write_bytes(b"synthetic-video-placeholder")
    config = AppConfig(
        project_root=tmp_path,
        source_roots=(source,),
        output_root=output,
        tools_dir=tools,
    )
    policy = build_policy(sources=(source,), output_root=output, tools_dir=tools)
    index = output / "media_index.json"
    index.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(source),
                "files": [
                    {
                        "id": "clip-001",
                        "relative_path": "camera/clip.mp4",
                        "extension": ".mp4",
                        "size_bytes": clip.stat().st_size,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return config, policy, index, clip


def _patch_preview_tools(
    monkeypatch: pytest.MonkeyPatch,
    *,
    probe_data: dict[str, object] | None = None,
    validation_data: dict[str, object] | None = None,
    render_returncode: int = 0,
    probe_returncode: int = 0,
    validation_returncode: int = 0,
    source_changed: bool = False,
) -> list[list[str]]:
    calls: list[list[str]] = []
    pinned = SimpleNamespace()
    monkeypatch.setattr(gui, "load_pinned_tools", lambda _path: pinned)
    digest_before = SimpleNamespace(sha256="before")
    digest_after = SimpleNamespace(sha256="after" if source_changed else "before")
    digests = iter([digest_before, digest_after])

    class FakeReader:
        def __init__(self, _policy: object) -> None:
            pass

        def check(self, _source: Path) -> object:
            return next(digests)

    monkeypatch.setattr(gui, "SourceReader", FakeReader)
    first_probe = probe_data or {
        "format": {"duration": "2.0"},
        "streams": [{"codec_type": "video", "width": 1920, "height": 1080}],
    }
    final_probe = validation_data or {
        "format": {"duration": "2.0"},
        "streams": [
            {
                "codec_type": "video",
                "codec_name": "h264",
                "nb_read_frames": "50",
                "avg_frame_rate": "25/1",
                "width": 1920,
                "height": 1080,
                "pix_fmt": "yuv420p",
                "color_primaries": "bt709",
                "color_transfer": "bt709",
                "color_space": "bt709",
                "color_range": "tv",
            }
        ],
    }

    def fake_run_tool(_exe: Path, args: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append(args)
        if len(calls) == 1:
            return SimpleNamespace(
                returncode=probe_returncode,
                stdout=json.dumps(first_probe),
                stderr="probe failure" if probe_returncode else "",
            )
        if len(calls) == 2:
            output_path = kwargs.get("output_path")
            if render_returncode == 0 and isinstance(output_path, Path):
                output_path.write_bytes(b"synthetic-render-output")
            return SimpleNamespace(
                returncode=render_returncode,
                stdout="",
                stderr="render failure" if render_returncode else "",
            )
        return SimpleNamespace(
            returncode=validation_returncode,
            stdout=json.dumps(final_probe),
            stderr="validation failure" if validation_returncode else "",
        )

    monkeypatch.setattr(gui, "run_tool", fake_run_tool)
    return calls


def test_preview_pipeline_uses_synthetic_tool_results_and_writes_only_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, clip = _preview_fixture(tmp_path)
    before = clip.read_bytes()
    calls = _patch_preview_tools(monkeypatch)

    output = gui.render_single_clip_preview(index, "clip-001", config, policy)

    assert output.is_file()
    assert output.stat().st_size > 0
    assert len(calls) == 3
    assert calls[0][0] == "-v"
    assert "-n" in calls[1]
    assert calls[2][0] == "-v"
    assert calls[1][calls[1].index("-preset") + 1] == "veryfast"
    assert calls[1][calls[1].index("-crf") + 1] == "23"
    assert calls[1][calls[1].index("-b:a") + 1] == "128k"
    assert calls[1][calls[1].index("-ar") + 1] == "48000"
    assert clip.read_bytes() == before


def test_preview_pipeline_rejects_probe_failure_and_duration_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, _clip = _preview_fixture(tmp_path)
    _patch_preview_tools(monkeypatch, probe_returncode=1)
    with pytest.raises(RuntimeError, match="FFprobe xatosi"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)

    _patch_preview_tools(
        monkeypatch,
        probe_data={
            "format": {"duration": "61.0"},
            "streams": [{"codec_type": "video", "width": 1920, "height": 1080}],
        },
    )
    with pytest.raises(ValueError, match="60 soniyagacha"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)


def test_preview_pipeline_rejects_missing_video_and_unsupported_dimensions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, _clip = _preview_fixture(tmp_path)
    _patch_preview_tools(
        monkeypatch,
        probe_data={"format": {"duration": "2.0"}, "streams": []},
    )
    with pytest.raises(ValueError, match="video oqimi"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)

    _patch_preview_tools(
        monkeypatch,
        probe_data={
            "format": {"duration": "2.0"},
            "streams": [{"codec_type": "video", "width": 5000, "height": 1080}],
        },
    )
    with pytest.raises(ValueError, match="maksimum 4K"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)


def test_preview_pipeline_detects_render_and_source_integrity_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, _clip = _preview_fixture(tmp_path)
    _patch_preview_tools(monkeypatch, render_returncode=1)
    with pytest.raises(RuntimeError, match="FFmpeg eksport xatosi"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)

    _patch_preview_tools(monkeypatch, source_changed=True)
    with pytest.raises(RuntimeError, match="hash"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)


def test_preview_pipeline_rejects_invalid_output_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, _clip = _preview_fixture(tmp_path)
    _patch_preview_tools(
        monkeypatch,
        validation_data={"format": {"duration": "2.0"}, "streams": []},
    )
    with pytest.raises(RuntimeError, match="video oqimi topilmadi"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)

    _patch_preview_tools(
        monkeypatch,
        validation_data={
            "format": {"duration": "2.0"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "nb_read_frames": "48",
                    "avg_frame_rate": "25/1",
                    "width": 1920,
                    "height": 1080,
                    "pix_fmt": "yuv420p",
                    "color_primaries": "bt709",
                    "color_transfer": "bt709",
                    "color_space": "bt709",
                    "color_range": "tv",
                }
            ]
        },
    )
    with pytest.raises(RuntimeError, match="texnik tekshiruvdan"):
        gui.render_single_clip_preview(index, "clip-001", config, policy)


def test_preview_pipeline_validates_audio_when_source_contains_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, policy, index, _clip = _preview_fixture(tmp_path)
    video_probe = {
        "codec_type": "video",
        "width": 1920,
        "height": 1080,
    }
    audio_probe = {
        "codec_type": "audio",
        "codec_name": "pcm_s16le",
        "sample_rate": "48000",
        "channels": 2,
    }
    validation_video = {
        "codec_type": "video",
        "codec_name": "h264",
        "nb_read_frames": "50",
        "avg_frame_rate": "25/1",
        "width": 1920,
        "height": 1080,
        "pix_fmt": "yuv420p",
        "color_primaries": "bt709",
        "color_transfer": "bt709",
        "color_space": "bt709",
        "color_range": "tv",
    }
    validation_audio = {
        "codec_type": "audio",
        "codec_name": "aac",
        "sample_rate": "48000",
        "channels": 2,
    }
    calls = _patch_preview_tools(
        monkeypatch,
        probe_data={
            "format": {"duration": "2.0"},
            "streams": [video_probe, audio_probe],
        },
        validation_data={
            "format": {"duration": "2.0"},
            "streams": [validation_video, validation_audio],
        },
    )
    output = gui.render_single_clip_preview(index, "clip-001", config, policy)
    assert output.is_file()
    assert calls[1][calls[1].index("-c:a") + 1] == "aac"
    assert calls[1][calls[1].index("-ac") + 1] == "2"
