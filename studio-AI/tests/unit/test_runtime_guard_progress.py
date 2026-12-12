from __future__ import annotations

import io
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from wedding_editor.core.policy import build_policy
from wedding_editor.core.runtime_guard import run_tool_with_progress
from wedding_editor.render.progress import RenderCancellationToken, RenderCancelledError


class _Pinned:
    def __init__(self, root: Path, binary: Path) -> None:
        self.root = root
        self._binary = binary

    def binary(self, _name: str):
        return SimpleNamespace(path=self._binary)

    @contextmanager
    def open_verified(self, _name: str):
        yield SimpleNamespace(path=self._binary)


class _FakeProcess:
    def __init__(self, *_args, **kwargs) -> None:
        self.stdout = io.StringIO(
            "frame=50\nfps=25.0\nout_time_us=2000000\nspeed=1.0x\nprogress=continue\n"
            "frame=100\nfps=25.0\nout_time_us=4000000\nspeed=1.0x\nprogress=end\n"
        )
        self.stderr = io.StringIO("synthetic stderr\n")
        self.returncode = None
        self.terminated = False
        self.killed = False
        self.waited = False
        self.args = _args
        self.kwargs = kwargs

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.waited = True
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


def _fixture(tmp_path: Path):
    source_root = tmp_path / "source"
    output_root = tmp_path / "output"
    tools_root = tmp_path / "tools"
    source_root.mkdir()
    output_root.mkdir()
    tools_root.mkdir()
    source = source_root / "source.mp4"
    source.write_bytes(b"synthetic")
    output = output_root / "result.mp4"
    binary = tools_root / "ffmpeg.exe"
    binary.write_bytes(b"synthetic executable")
    policy = build_policy(
        sources=(source_root,), output_root=output_root, tools_dir=tools_root
    )
    pinned = _Pinned(tools_root, binary)
    args = [
        "-hide_banner",
        "-progress",
        "pipe:1",
        "-n",
        "-i",
        str(source),
        "-f",
        "mp4",
        str(output),
    ]
    return source, output, binary, tools_root, policy, pinned, args


def test_progress_runner_parses_progress_and_drains_both_pipes(tmp_path, monkeypatch):
    _source, output, binary, tools_root, policy, pinned, args = _fixture(tmp_path)
    process = _FakeProcess()
    launch_kwargs = []
    monkeypatch.setattr(
        "wedding_editor.core.runtime_guard.subprocess.Popen",
        lambda *a, **kw: (launch_kwargs.append(kw) or process),
    )
    token = RenderCancellationToken()
    updates = []

    result = run_tool_with_progress(
        binary,
        args,
        tools_dir=tools_root,
        policy=policy,
        input_paths=[_source],
        output_path=output,
        pinned=pinned,
        timeout=5,
        cancellation_token=token,
        progress_callback=updates.append,
        total_frames=100,
        duration_us=4_000_000,
    )

    assert result.returncode == 0
    assert "synthetic stderr" in result.stderr
    assert [item.percent for item in updates] == [50.0, 99.9]
    assert updates[-1].ended is True
    assert launch_kwargs[0]["shell"] is False
    assert process.terminated is False
    assert process.waited is True


def test_progress_runner_cancels_only_its_child_process(tmp_path, monkeypatch):
    _source, output, binary, tools_root, policy, pinned, args = _fixture(tmp_path)
    process = _FakeProcess()
    monkeypatch.setattr(
        "wedding_editor.core.runtime_guard.subprocess.Popen",
        lambda *a, **kw: process,
    )
    token = RenderCancellationToken()

    def cancel_after_first_update(_progress):
        token.request_cancel()

    with pytest.raises(RenderCancelledError):
        run_tool_with_progress(
            binary,
            args,
            tools_dir=tools_root,
            policy=policy,
            input_paths=[_source],
            output_path=output,
            pinned=pinned,
            timeout=5,
            cancellation_token=token,
            progress_callback=cancel_after_first_update,
            total_frames=100,
            duration_us=4_000_000,
        )

    assert process.terminated is True
    assert process.waited is True
    assert process.killed is False
