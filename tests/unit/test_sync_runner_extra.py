"""``analysis.sync_runner`` uchun qo'shimcha xato-yo'l testlari.

Mavjud ``test_analysis_coverage_paths.py`` ni **to'ldiradi** (o'chirmaydi).
Faqat sintetik ma'lumot va mock ishlatiladi: haqiqiy media, FFmpeg yoki Premiere
chaqirilmaydi.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import wedding_editor.analysis.sync_runner as sync_module
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter


def _record(
    media_id: str,
    relative_path: str,
    *,
    duration: str = "4.0",
    audio: bool = True,
) -> dict[str, object]:
    record: dict[str, object] = {
        "id": media_id,
        "relative_path": relative_path,
        "extension": ".mp4",
        "duration_seconds": duration,
        "sha256": None,
        "size_bytes": len(f"{relative_path.split('/')[0]}-synthetic".encode()),
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "r_frame_rate": "25/1",
                "width": 1920,
                "height": 1080,
            }
        ],
    }
    if audio:
        record["streams"].append({"codec_type": "audio", "sample_rate": "16000"})  # type: ignore[union-attr]
    return record


def _roots(tmp_path: Path) -> tuple[Path, Path, Path, ProtectionPolicy, SafeWriter]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)
    return source, output, tools, policy, SafeWriter(output)


class _FakePinned:
    def __init__(self, root: Path) -> None:
        self.root = root

    def verify(self) -> None:
        return None


def _install_fake_pinned(monkeypatch: pytest.MonkeyPatch, tools: Path) -> None:
    monkeypatch.setattr(sync_module, "load_pinned_tools", lambda _path: _FakePinned(tools))


def _source_camera(source: Path, camera: str) -> None:
    folder = source / camera
    folder.mkdir()
    (folder / "clip.mp4").write_bytes(f"{camera}-synthetic".encode())


def _config(source: Path, output: Path, tools: Path) -> AppConfig:
    return AppConfig(source_roots=(source,), output_root=output, tools_dir=tools)


# --- 50: dict bo'lmagan yozuvlar o'tkazib yuboriladi ------------------------


def test_sync_runner_skips_non_mapping_records(tmp_path: Path) -> None:
    source, _output, _tools, policy, writer = _roots(tmp_path)
    config = _config(source, writer.root, _tools)

    report = sync_module.run_audio_sync(
        ["matn", 42, None],  # type: ignore[list-item]
        source_root=source,
        config=config,
        policy=policy,
        writer=writer,
    )

    assert report["status"] == "not_applicable"
    assert report["camera_count"] == 0


# --- 58-59: MediaError bergan yozuv (video stream yo'q) o'tkazib yuboriladi -


def test_sync_runner_skips_records_with_invalid_media_metadata(tmp_path: Path) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    config = _config(source, output, tools)
    audio_only = {
        "id": "bad",
        "relative_path": "cam-a/clip.mp4",
        "duration_seconds": "4.0",
        "streams": [{"codec_type": "audio"}],
    }

    report = sync_module.run_audio_sync(
        [audio_only], source_root=source, config=config, policy=policy, writer=writer
    )

    assert report["status"] == "not_applicable"


# --- 62->48: bir kamerada eng uzun yozuv saqlanadi --------------------------


def test_sync_runner_keeps_the_longest_recording_per_camera(tmp_path: Path) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    config = _config(source, output, tools)
    longer = _record("cam-a-long", "cam-a/long.mp4", duration="4.0")
    shorter = _record("cam-a-short", "cam-a/short.mp4", duration="2.0")

    report = sync_module.run_audio_sync(
        [longer, shorter], source_root=source, config=config, policy=policy, writer=writer
    )

    assert report["status"] == "not_applicable"
    assert report["camera_count"] == 1


def test_sync_runner_fails_closed_when_camera_has_multiple_clips(
    tmp_path: Path,
) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    _source_camera(source, "cam-a")
    _source_camera(source, "cam-b")
    records = [
        _record("a1", "cam-a/clip.mp4", duration="12.0"),
        _record("a2", "cam-a/clip-02.mp4", duration="8.0"),
        _record("b1", "cam-b/clip.mp4", duration="10.0"),
    ]
    config = _config(source, output, tools)

    report = sync_module.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=writer,
    )

    assert report["status"] == "review_required"
    assert report["sync_mode"] == "multi_clip_requires_clip_aware_sync"
    assert report["camera_clip_counts"] == {"cam-a": 2, "cam-b": 1}
    assert report["pairs"] == []
    assert not (output / "sync_audio").exists()


# --- 89: SOURCE bo'lmagan manba yo'li rad etiladi ---------------------------


def test_sync_runner_rejects_source_path_that_is_not_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    _install_fake_pinned(monkeypatch, tools)
    for camera in ("cam-x", "cam-y"):
        folder = output / camera
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(b"synthetic-output")
    records = [
        _record("x", "../output/cam-x/clip.mp4"),
        _record("y", "../output/cam-y/clip.mp4"),
    ]
    config = _config(source, output, tools)

    with pytest.raises(MediaError, match="escapes its source root"):
        sync_module.run_audio_sync(
            records, source_root=source, config=config, policy=policy, writer=writer
        )


# --- 128: ajratish vaqtida manba o'zgargani aniqlanadi ----------------------


def test_sync_runner_detects_source_change_during_extraction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    _install_fake_pinned(monkeypatch, tools)
    for camera in ("cam-a", "cam-b"):
        _source_camera(source, camera)
    records = [
        _record("a", "cam-a/clip.mp4"),
        _record("b", "cam-b/clip.mp4"),
    ]
    before = SimpleNamespace(sha256="a" * 64, size=10, mtime_ns=1)
    after = SimpleNamespace(sha256="b" * 64, size=10, mtime_ns=1)
    checks = iter([before, after])

    class FakeReader:
        def __init__(self, _policy: object) -> None:
            pass

        def check(self, _path: Path) -> object:
            return next(checks)

    def fake_run_tool(_exe: Path, _args: list[str], **kwargs: object) -> SimpleNamespace:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(sync_module, "SourceReader", FakeReader)
    monkeypatch.setattr(sync_module, "run_tool", fake_run_tool)
    config = _config(source, output, tools)

    with pytest.raises(MediaError, match="manba o'zgardi"):
        sync_module.run_audio_sync(
            records, source_root=source, config=config, policy=policy, writer=writer
        )


# --- 131: kutilmagan sample rate rad etiladi --------------------------------


def test_sync_runner_rejects_unexpected_sample_rate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, tools, policy, writer = _roots(tmp_path)
    _install_fake_pinned(monkeypatch, tools)
    for camera in ("cam-a", "cam-b"):
        _source_camera(source, camera)
    records = [
        _record("a", "cam-a/clip.mp4"),
        _record("b", "cam-b/clip.mp4"),
    ]
    digest = SimpleNamespace(sha256="a" * 64, size=10, mtime_ns=1)

    class FakeReader:
        def __init__(self, _policy: object) -> None:
            pass

        def check(self, _path: Path) -> object:
            return digest

    def fake_run_tool(_exe: Path, _args: list[str], **kwargs: object) -> SimpleNamespace:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(sync_module, "SourceReader", FakeReader)
    monkeypatch.setattr(sync_module, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_module.sf,
        "read",
        lambda *_args, **_kwargs: (np.zeros(320, dtype=np.float32), 8000),
    )
    config = _config(source, output, tools)

    with pytest.raises(MediaError, match="sample rate"):
        sync_module.run_audio_sync(
            records, source_root=source, config=config, policy=policy, writer=writer
        )
