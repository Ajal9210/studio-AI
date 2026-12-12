"""Runtime protection for filesystem writes and external tools."""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .errors import ToolIntegrityError, WriteDeniedError
from .paths import normalize_path
from .policy import PathRole, ProtectionPolicy

if TYPE_CHECKING:
    from .pinned_tools import PinnedTools

__all__ = ["install_runtime_audit_hook", "run_tool", "run_tool_with_progress"]
_ACTIVE_POLICIES: list[ProtectionPolicy] = []
_HOOK_INSTALLED = False
_BLOCKED_PROTOCOL = re.compile(
    r"(?i)(?:^|[=,])(?:pipe|concat|subfile|crypto|data|http|https|ftp|tcp|udp|rtmp|rtsp):"
)
_WRITE_FLAGS = (
    getattr(os, "O_WRONLY", 1)
    | getattr(os, "O_RDWR", 2)
    | getattr(os, "O_CREAT", 0)
    | getattr(os, "O_TRUNC", 0)
    | getattr(os, "O_APPEND", 0)
)


def _as_path(value: Any) -> Path | None:
    if isinstance(value, int):
        return None
    try:
        return normalize_path(os.fspath(value))
    except (TypeError, ValueError, OSError):
        return None


def _deny_if_protected(value: Any, operation: str) -> None:
    path = _as_path(value)
    if path is None:
        return
    for policy in tuple(_ACTIVE_POLICIES):
        role = policy.role_of(path)
        if role in (PathRole.SOURCE, PathRole.TOOLS):
            raise PermissionError(
                f"Runtime protection blocked {operation} on {role.value} path: {path}"
            )


def _audit_hook(event: str, args: tuple[Any, ...]) -> None:
    if not _ACTIVE_POLICIES:
        return
    if event == "open" and args:
        mode = args[1] if len(args) > 1 else None
        flags = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
        writes = (isinstance(mode, str) and any(ch in mode for ch in "wax+")) or bool(
            flags & _WRITE_FLAGS
        )
        if writes:
            _deny_if_protected(args[0], "open-for-write")
    elif event in {"os.remove", "os.unlink", "os.rmdir", "os.mkdir"} and args:
        _deny_if_protected(args[0], event)
    elif event in {"os.rename", "os.replace"} and len(args) >= 2:
        _deny_if_protected(args[0], event)
        _deny_if_protected(args[1], event)
    elif event in {"os.chmod", "os.chown", "os.utime", "os.truncate"} and args:
        _deny_if_protected(args[0], event)


def install_runtime_audit_hook(policy: ProtectionPolicy) -> None:
    """Process-wide, irreversible audit hook; repeated policy activation is idempotent."""
    global _HOOK_INSTALLED
    # One active application policy per process. The hook itself is permanent,
    # but a later explicit activation replaces the active scope (useful for
    # CLI invocations embedded in test runners and long-lived frontends).
    _ACTIVE_POLICIES[:] = [policy]
    if not _HOOK_INSTALLED:
        sys.addaudithook(_audit_hook)
        _HOOK_INSTALLED = True


def _validate_tool(executable: Path, tools_dir: Path) -> Path:
    tool, root = normalize_path(executable), normalize_path(tools_dir)
    if not tool.is_relative_to(root) or tool.parent != root:
        raise WriteDeniedError(f"Tashqi dastur tools papkasida emas: {tool}")
    if tool.name.casefold() not in {"ffmpeg.exe", "ffprobe.exe", "ffmpeg", "ffprobe"}:
        raise WriteDeniedError(f"Ruxsat etilmagan tashqi dastur: {tool.name}")
    if not tool.is_file():
        raise WriteDeniedError(f"Tashqi dastur topilmadi: {tool}")
    return tool


def _spawn(tool: Path, argv: Sequence[str], timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(tool), *argv],
        shell=False,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        close_fds=True,
        creationflags=(getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0),
    )


def run_tool(
    executable: Path | str,
    args: Sequence[str],
    *,
    tools_dir: Path | str,
    policy: ProtectionPolicy | None = None,
    input_paths: Sequence[Path | str] = (),
    output_path: Path | str | None = None,
    pinned: PinnedTools | None = None,
    timeout: float = 300.0,
) -> subprocess.CompletedProcess[str]:
    """Run pinned ffmpeg/ffprobe with explicit paths and shell=False.

    ``pinned`` berilganda binar VERSION.lock'ga solishtiriladi va ishga tushish
    davomida exclusive handle ushlab turiladi (nom bog'lanishi + o'zgarmaslik).
    ``pinned`` berilmasa, ``-version`` tekshiruvi rad etiladi (V5).
    """
    if pinned is not None and normalize_path(tools_dir) != pinned.root:
        raise ToolIntegrityError(
            "Tools papkasi pinned tools ildizi bilan mos emas.",
            hint="pinned=load_pinned_tools(tools_dir) bilan bir xil papka bo'lishi shart.",
        )
    tool = _validate_tool(Path(executable), Path(tools_dir))
    if pinned is not None:
        pinned.binary(tool.name)
    if policy is not None and (
        policy.tools_dir is None or normalize_path(tools_dir) != policy.tools_dir
    ):
        raise WriteDeniedError(
            "Tools papkasi ProtectionPolicy ichidagi pinned tools_dir bilan mos emas."
        )
    if not isinstance(args, Sequence) or isinstance(args, (str, bytes)):
        raise WriteDeniedError("Argumentlar alohida satrlar ro'yxati bo'lishi kerak.")
    argv = list(args)
    if not argv or any(not isinstance(a, str) or "\x00" in a for a in argv):
        raise WriteDeniedError("Bo'sh yoki noto'g'ri tashqi dastur argumentlari.")
    if any(a.casefold() in {"-y", "-overwrite_output"} for a in argv):
        raise WriteDeniedError("Mavjud fayl ustidan yozish taqiqlangan (-y).")
    if any(_BLOCKED_PROTOCOL.search(a) for a in argv):
        raise WriteDeniedError("Xavfli yoki tarmoq protokoli bloklandi.")
    version_probe = argv == ["-version"]
    if version_probe and pinned is None:
        raise ToolIntegrityError(
            "`-version` tekshiruvi faqat pinned (tekshirilgan) binar orqali bajariladi.",
            hint="run_tool(..., pinned=load_pinned_tools(tools_dir)) dan foydalaning.",
        )
    inputs = tuple(normalize_path(p) for p in input_paths)
    if version_probe:
        if inputs or output_path is not None:
            raise WriteDeniedError("Version probe fayl yo'llarini qabul qilmaydi.")
    else:
        if not inputs or policy is None:
            raise WriteDeniedError("Media chaqiruvi uchun input_paths va ProtectionPolicy shart.")
        for src in inputs:
            policy.assert_readable(src)
            if not any(_as_path(arg) == src for arg in argv):
                raise WriteDeniedError(f"Input argumentlarda yo'q: {src}")
        if tool.name.casefold().startswith("ffmpeg"):
            declared_ffmpeg_inputs = []
            for index, item in enumerate(argv[:-1]):
                if item == "-i":
                    declared_ffmpeg_inputs.append(normalize_path(argv[index + 1]))
            if tuple(declared_ffmpeg_inputs) != inputs:
                raise WriteDeniedError(
                    "Har bir FFmpeg input faqat aniq -i argumenti bilan e'lon qilinishi shart."
                )
            if output_path is None:
                raise WriteDeniedError("FFmpeg output_path aniq berilishi shart.")
            output = normalize_path(output_path)
            policy.assert_writable(output)
            if not any(_as_path(arg) == output for arg in argv):
                raise WriteDeniedError("output_path argumentlarda yo'q.")
            if output in inputs:
                raise WriteDeniedError("Input faylni output sifatida ishlatish taqiqlangan.")
            if _as_path(argv[-1]) != output:
                raise WriteDeniedError("Output yo'li oxirgi argument bo'lishi shart.")
        elif output_path is not None:
            raise WriteDeniedError("FFprobe output_path qabul qilmaydi.")
    if tool.name.casefold().startswith("ffmpeg") and not version_probe and "-n" not in argv:
        argv.insert(0, "-n")
    if pinned is None:
        return _spawn(tool, argv, timeout)
    with pinned.open_verified(tool.name) as verified:
        return _spawn(verified.path, argv, timeout)


def run_tool_with_progress(
    executable: Path | str,
    args: Sequence[str],
    *,
    tools_dir: Path | str,
    policy: ProtectionPolicy,
    input_paths: Sequence[Path | str],
    output_path: Path | str,
    pinned: PinnedTools,
    timeout: float,
    cancellation_token: Any,
    progress_callback: Any,
    total_frames: int,
    duration_us: int,
) -> subprocess.CompletedProcess[str]:
    """Run a pinned FFmpeg child while draining progress/stdout and stderr.

    Cancellation terminates and, if needed, kills only the Popen child created
    by this call. It never searches for or signals a process by executable name.
    """
    from wedding_editor.render.progress import RenderCancelledError, parse_ffmpeg_progress

    if not isinstance(args, Sequence) or isinstance(args, (str, bytes)):
        raise WriteDeniedError("Argumentlar alohida satrlar ro'yxati bo'lishi kerak.")
    argv = list(args)
    if not argv or any(not isinstance(a, str) or "\x00" in a for a in argv):
        raise WriteDeniedError("Bo'sh yoki noto'g'ri tashqi dastur argumentlari.")
    if any(a.casefold() in {"-y", "-overwrite_output"} for a in argv):
        raise WriteDeniedError("Mavjud fayl ustidan yozish taqiqlangan (-y).")
    if any(a != "pipe:1" and _BLOCKED_PROTOCOL.search(a) for a in argv):
        raise WriteDeniedError("Xavfli yoki tarmoq protokoli bloklandi.")
    progress_flags = [index for index, value in enumerate(argv) if value == "-progress"]
    if (
        len(progress_flags) != 1
        or progress_flags[0] + 1 >= len(argv)
        or argv[progress_flags[0] + 1] != "pipe:1"
        or argv.count("pipe:1") != 1
    ):
        raise WriteDeniedError("Faqat stdout progress pipe ruxsat etiladi.")
    cancellation_token.raise_if_cancelled()
    tool = _validate_tool(Path(executable), Path(tools_dir))
    if not tool.name.casefold().startswith("ffmpeg"):
        raise WriteDeniedError("Progress subprocess faqat FFmpeg uchun ruxsat etiladi.")
    if normalize_path(tools_dir) != pinned.root:
        raise ToolIntegrityError("Tools papkasi pinned tools ildizi bilan mos emas.")
    pinned.binary(tool.name)
    if policy.tools_dir is None or normalize_path(tools_dir) != policy.tools_dir:
        raise WriteDeniedError("Tools papkasi ProtectionPolicy bilan mos emas.")

    inputs = tuple(normalize_path(p) for p in input_paths)
    if not inputs:
        raise WriteDeniedError("FFmpeg input_paths bo'sh bo'lishi mumkin emas.")
    for source in inputs:
        policy.assert_readable(source)
        if not any(_as_path(arg) == source for arg in argv):
            raise WriteDeniedError(f"Input argumentlarda yo'q: {source}")
    declared = tuple(
        normalize_path(argv[index + 1])
        for index, value in enumerate(argv[:-1])
        if value == "-i"
    )
    if declared != inputs:
        raise WriteDeniedError("FFmpeg inputlar aniq -i argumentlari bilan mos bo'lishi shart.")
    output = normalize_path(output_path)
    policy.assert_writable(output)
    if output in inputs or not any(_as_path(arg) == output for arg in argv):
        raise WriteDeniedError("FFmpeg output yo'li xavfsiz yoki aniq ko'rsatilmagan.")
    if _as_path(argv[-1]) != output:
        raise WriteDeniedError("Output yo'li oxirgi argument bo'lishi shart.")
    if "-n" not in argv:
        argv.insert(0, "-n")
    if "-progress" not in argv or "pipe:1" not in argv:
        raise WriteDeniedError("Progress pipe aniq -progress pipe:1 bilan yoqilishi shart.")

    events: queue.Queue[tuple[str, str | None]] = queue.Queue()
    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    process: subprocess.Popen[str] | None = None

    def drain(stream: Any, channel: str) -> None:
        try:
            for line in iter(stream.readline, ""):
                events.put((channel, line))
        finally:
            events.put((channel, None))
            stream.close()

    def stop_child(child: subprocess.Popen[str]) -> None:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

    with pinned.open_verified(tool.name) as verified:
        process = subprocess.Popen(
            [str(verified.path), *argv],
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            close_fds=True,
            creationflags=(
                getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            ),
        )
        assert process.stdout is not None and process.stderr is not None
        readers = (
            threading.Thread(target=drain, args=(process.stdout, "stdout"), daemon=True),
            threading.Thread(target=drain, args=(process.stderr, "stderr"), daemon=True),
        )
        for reader_thread in readers:
            reader_thread.start()

        block: list[str] = []
        closed = {"stdout": False, "stderr": False}
        started = time.monotonic()
        try:
            while not all(closed.values()):
                if cancellation_token.is_cancelled:
                    stop_child(process)
                    raise RenderCancelledError("Render cancellation was requested")
                if time.monotonic() - started > timeout:
                    stop_child(process)
                    raise subprocess.TimeoutExpired([str(tool), *argv], timeout)
                try:
                    channel, line = events.get(timeout=0.05)
                except queue.Empty:
                    if process.poll() is not None and all(closed.values()):
                        break
                    continue
                if line is None:
                    closed[channel] = True
                    continue
                if channel == "stderr":
                    stderr_lines.append(line)
                    if len(stderr_lines) > 2000:
                        del stderr_lines[:1000]
                    continue
                stdout_lines.append(line)
                block.append(line.rstrip("\r\n"))
                if line.startswith("progress="):
                    parsed = parse_ffmpeg_progress(
                        block, total_frames=total_frames, duration_us=duration_us
                    )
                    if progress_callback is not None:
                        progress_callback(parsed)
                    block.clear()
            return_code = process.wait()
        except BaseException:
            if process.poll() is None:
                stop_child(process)
            raise
        finally:
            for reader_thread in readers:
                reader_thread.join(timeout=1.0)

    return subprocess.CompletedProcess(
        args=[str(tool), *argv],
        returncode=return_code,
        stdout="".join(stdout_lines),
        stderr="".join(stderr_lines),
    )
