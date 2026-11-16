"""V5 — ``-version`` faqat pinned/tekshirilgan binar orqali ishga tushadi.

Sintetik paket (``tmp_path``) ishlatiladi; real ``tools\\ffmpeg`` ochilmaydi.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from wedding_editor.core import runtime_guard
from wedding_editor.core.errors import ToolIntegrityError
from wedding_editor.core.pinned_tools import load_pinned_tools

FFMPEG = b"ffmpeg-synthetic-payload"
FFPROBE = b"ffprobe-synthetic-payload"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_lock(lock: Path, *, include_ffprobe: bool = True) -> None:
    binaries = {
        "ffmpeg.exe": {"size": len(FFMPEG), "sha256": _sha(FFMPEG)},
    }
    if include_ffprobe:
        binaries["ffprobe.exe"] = {"size": len(FFPROBE), "sha256": _sha(FFPROBE)}
    lock.write_text(
        yaml.safe_dump(
            {
                "version": "1.2.3-test",
                "source": "https://example.invalid/ffmpeg.zip",
                "pinned_at_utc": "2026-11-13",
                "binaries": binaries,
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


@pytest.fixture
def layout(tmp_path: Path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    pkg = tmp_path / "ffpkg"
    bin_dir = pkg / "bin"
    source.mkdir()
    output.mkdir()
    bin_dir.mkdir(parents=True)
    (source / "clip.mp4").write_bytes(b"original")
    (bin_dir / "ffmpeg.exe").write_bytes(FFMPEG)
    (bin_dir / "ffprobe.exe").write_bytes(FFPROBE)
    _write_lock(pkg / "VERSION.lock")
    return source, output, bin_dir


def _patch_run(monkeypatch) -> None:
    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(command, 0, "ffmpeg version 1.2.3-test", "")

    monkeypatch.setattr(runtime_guard.subprocess, "run", fake_run)


def test_version_probe_without_pinned_raises(layout) -> None:
    _source, _output, bin_dir = layout
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(bin_dir / "ffmpeg.exe", ["-version"], tools_dir=bin_dir)


@pytest.mark.skipif(os.name != "nt", reason="Pinned execution holds an exclusive Win32 handle")
def test_version_probe_with_pinned_runs(layout, monkeypatch) -> None:
    _source, _output, bin_dir = layout
    pinned = load_pinned_tools(bin_dir)
    _patch_run(monkeypatch)
    result = runtime_guard.run_tool(
        bin_dir / "ffmpeg.exe", ["-version"], tools_dir=bin_dir, pinned=pinned
    )
    assert result.returncode == 0


def test_version_probe_with_tampered_pinned_raises(layout, monkeypatch) -> None:
    _source, _output, bin_dir = layout
    pinned = load_pinned_tools(bin_dir)
    (bin_dir / "ffmpeg.exe").write_bytes(b"tampered-payload")
    _patch_run(monkeypatch)
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(
            bin_dir / "ffmpeg.exe", ["-version"], tools_dir=bin_dir, pinned=pinned
        )


def test_tools_dir_mismatch_raises(layout, monkeypatch) -> None:
    _source, _output, bin_dir = layout
    pinned = load_pinned_tools(bin_dir)
    other = bin_dir.parent / "other"
    other.mkdir()
    _patch_run(monkeypatch)
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(
            bin_dir / "ffmpeg.exe", ["-version"], tools_dir=other, pinned=pinned
        )


def test_version_probe_rejects_undeclared_binary(layout, monkeypatch) -> None:
    _source, _output, bin_dir = layout
    undeclared = bin_dir / "ffprobe"  # VERSION.lock'da faqat "ffprobe.exe" e'lon qilingan
    undeclared.write_bytes(FFPROBE)
    pinned = load_pinned_tools(bin_dir)
    _patch_run(monkeypatch)
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(undeclared, ["-version"], tools_dir=bin_dir, pinned=pinned)
