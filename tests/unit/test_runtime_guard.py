from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from wedding_editor.core import runtime_guard
from wedding_editor.core.errors import ToolIntegrityError, WriteDeniedError
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.policy import build_policy

_PINNED_FFMPEG = b"ffmpeg-synthetic-payload"
_PINNED_FFPROBE = b"ffprobe-synthetic-payload"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def pinned_layout(tmp_path: Path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    pkg = tmp_path / "ffpkg"
    bin_dir = pkg / "bin"
    source.mkdir()
    output.mkdir()
    bin_dir.mkdir(parents=True)
    media = source / "clip.mp4"
    media.write_bytes(b"original")
    (bin_dir / "ffmpeg.exe").write_bytes(_PINNED_FFMPEG)
    (bin_dir / "ffprobe.exe").write_bytes(_PINNED_FFPROBE)
    (pkg / "VERSION.lock").write_text(
        yaml.safe_dump(
            {
                "version": "1.2.3-test",
                "source": "https://example.invalid/ffmpeg.zip",
                "pinned_at_utc": "2026-11-13",
                "binaries": {
                    "ffmpeg.exe": {"size": len(_PINNED_FFMPEG), "sha256": _sha(_PINNED_FFMPEG)},
                    "ffprobe.exe": {"size": len(_PINNED_FFPROBE), "sha256": _sha(_PINNED_FFPROBE)},
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return source, output, bin_dir, media


@pytest.fixture
def layout(tmp_path: Path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    media = source / "clip.mp4"
    media.write_bytes(b"original")
    binary = tools / "ffmpeg.exe"
    binary.write_bytes(b"fake executable")
    return source, output, tools, media, binary


def test_run_tool_uses_argv_and_shell_false(layout, monkeypatch):
    source, output, tools, media, binary = layout
    policy = build_policy(sources=[source], output_root=output, tools_dir=tools)
    target = output / "render.mp4"
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr(runtime_guard.subprocess, "run", fake_run)
    result = runtime_guard.run_tool(
        binary,
        ["-i", str(media), str(target)],
        tools_dir=tools,
        policy=policy,
        input_paths=[media],
        output_path=target,
    )
    assert result.returncode == 0
    assert captured["shell"] is False
    assert (
        captured["command"][0] == str(binary.resolve()).casefold()
        or Path(captured["command"][0]) == binary.resolve()
    )
    assert captured["stdin"] is subprocess.DEVNULL
    assert captured["creationflags"] == (
        getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    )


@pytest.mark.parametrize(
    "args",
    [
        ["-y", "-i", "clip.mp4", "out.mp4"],
        ["-i", "concat:clip.mp4", "out.mp4"],
        ["-i", "pipe:0", "out.mp4"],
        ["-i", "https://example.invalid/a.mp4", "out.mp4"],
    ],
)
def test_run_tool_rejects_overwrite_and_unsafe_protocols(layout, args):
    source, output, tools, media, binary = layout
    policy = build_policy(sources=[source], output_root=output, tools_dir=tools)
    with pytest.raises(WriteDeniedError):
        runtime_guard.run_tool(
            binary,
            args,
            tools_dir=tools,
            policy=policy,
            input_paths=[media],
            output_path=output / "out.mp4",
        )


def test_run_tool_rejects_output_that_is_source(layout):
    source, output, tools, media, binary = layout
    policy = build_policy(sources=[source], output_root=output, tools_dir=tools)
    with pytest.raises(WriteDeniedError):
        runtime_guard.run_tool(
            binary,
            ["-i", str(media), str(media)],
            tools_dir=tools,
            policy=policy,
            input_paths=[media],
            output_path=media,
        )


def test_run_tool_rejects_unapproved_binary(layout):
    _source, _output, tools, _media, _binary = layout
    other = tools / "evil.exe"
    other.write_bytes(b"x")
    with pytest.raises(WriteDeniedError):
        runtime_guard.run_tool(other, ["-version"], tools_dir=tools)


def test_runtime_hook_blocks_source_write_and_delete(layout):
    source, output, tools, media, _binary = layout
    script = """
import sys
from pathlib import Path
from wedding_editor.core.policy import build_policy
from wedding_editor.core.runtime_guard import install_runtime_audit_hook
src=Path(sys.argv[1]); out=Path(sys.argv[2]); tools=Path(sys.argv[3])
policy=build_policy(sources=[src],output_root=out,tools_dir=tools)
install_runtime_audit_hook(policy)
try:
    (src/'clip.mp4').write_bytes(b'changed')
except PermissionError:
    print('WRITE_BLOCKED')
else:
    raise SystemExit('source write was not blocked')
try:
    (src/'clip.mp4').unlink()
except PermissionError:
    print('DELETE_BLOCKED')
else:
    raise SystemExit('source delete was not blocked')
(out/'safe.txt').write_text('allowed')
print('OUTPUT_ALLOWED')
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(source), str(output), str(tools)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "WRITE_BLOCKED" in result.stdout
    assert "DELETE_BLOCKED" in result.stdout
    assert "OUTPUT_ALLOWED" in result.stdout
    assert media.read_bytes() == b"original"
    assert (output / "safe.txt").read_text() == "allowed"


@pytest.mark.skipif(os.name != "nt", reason="Exclusive Win32 file handles require Windows")
def test_run_tool_with_pinned_holds_verified_handle(pinned_layout, monkeypatch):
    source, output, bin_dir, media = pinned_layout
    policy = build_policy(sources=[source], output_root=output, tools_dir=bin_dir)
    pinned = load_pinned_tools(bin_dir)
    target = output / "render.mp4"
    captured = {}

    def fake_run(command, **kwargs):
        try:
            (bin_dir / "ffmpeg.exe").write_bytes(b"swap-attempt")
        except PermissionError:
            captured["write_blocked"] = True
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr(runtime_guard.subprocess, "run", fake_run)
    result = runtime_guard.run_tool(
        bin_dir / "ffmpeg.exe",
        ["-i", str(media), str(target)],
        tools_dir=bin_dir,
        policy=policy,
        input_paths=[media],
        output_path=target,
        pinned=pinned,
    )
    assert result.returncode == 0
    assert captured.get("write_blocked") is True
    assert (bin_dir / "ffmpeg.exe").read_bytes() == _PINNED_FFMPEG


def test_run_tool_pinned_rejects_tampered_binary(pinned_layout):
    source, output, bin_dir, media = pinned_layout
    policy = build_policy(sources=[source], output_root=output, tools_dir=bin_dir)
    pinned = load_pinned_tools(bin_dir)
    target = output / "render.mp4"
    (bin_dir / "ffmpeg.exe").write_bytes(b"tampered-payload")
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(
            bin_dir / "ffmpeg.exe",
            ["-i", str(media), str(target)],
            tools_dir=bin_dir,
            policy=policy,
            input_paths=[media],
            output_path=target,
            pinned=pinned,
        )


def test_run_tool_pinned_rejects_tools_dir_mismatch(pinned_layout):
    _source, _output, bin_dir, _media = pinned_layout
    pinned = load_pinned_tools(bin_dir)
    other = bin_dir.parent / "other"
    other.mkdir()
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(
            bin_dir / "ffmpeg.exe", ["-version"], tools_dir=other, pinned=pinned
        )


def test_run_tool_pinned_rejects_undeclared_tool(pinned_layout):
    _source, _output, bin_dir, _media = pinned_layout
    undeclared = bin_dir / "ffmpeg"  # VERSION.lock'da faqat "ffmpeg.exe" e'lon qilingan
    undeclared.write_bytes(_PINNED_FFMPEG)
    pinned = load_pinned_tools(bin_dir)
    with pytest.raises(ToolIntegrityError):
        runtime_guard.run_tool(undeclared, ["-version"], tools_dir=bin_dir, pinned=pinned)
