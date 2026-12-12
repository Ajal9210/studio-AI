"""``core.runtime_guard`` uchun qo'shimcha xato-yo'l testlari.

Mavjud ``test_runtime_guard.py`` ni **to'ldiradi**. Audit hook ichki funksiyalari
to'g'ridan-to'g'ri chaqiriladi, chunki haqiqiy hook alohida jarayonda sinaladi.
Faqat sintetik fayl va papkalar ishlatiladi.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from wedding_editor.core import runtime_guard
from wedding_editor.core.errors import WriteDeniedError
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.policy import ProtectionPolicy

_PINNED_FFMPEG = b"ffmpeg-synthetic-payload"
_PINNED_FFPROBE = b"ffprobe-synthetic-payload"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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
    probe = tools / "ffprobe.exe"
    probe.write_bytes(b"fake probe")
    return source, output, tools, media, binary, probe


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


def _policy(source: Path, output: Path, tools: Path) -> ProtectionPolicy:
    return ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)


# --- _as_path: yo'l bo'lmagan qiymatlar ------------------------------------


def test_as_path_returns_none_for_ints_and_invalid_values() -> None:
    assert runtime_guard._as_path(7) is None
    assert runtime_guard._as_path(object()) is None


# --- _deny_if_protected: SOURCE/TOOLS himoyasi -----------------------------


def test_deny_if_protected_blocks_source_and_tools_only(
    layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    monkeypatch.setattr(runtime_guard, "_ACTIVE_POLICIES", [policy])

    with pytest.raises(PermissionError, match="open-for-write"):
        runtime_guard._deny_if_protected(media, "open-for-write")
    with pytest.raises(PermissionError, match="tools"):
        runtime_guard._deny_if_protected(binary, "open-for-write")

    # OUTPUT va int/None qiymatlar o'tadi (xato ko'tarilmaydi).
    runtime_guard._deny_if_protected(output / "ok.txt", "open-for-write")
    runtime_guard._deny_if_protected(3, "open-for-write")


# --- _audit_hook: hodisa turlari -------------------------------------------


def test_audit_hook_noop_without_active_policies(layout, monkeypatch: pytest.MonkeyPatch) -> None:
    _source, _output, _tools, media, _binary, _probe = layout
    monkeypatch.setattr(runtime_guard, "_ACTIVE_POLICIES", [])

    runtime_guard._audit_hook("open", (media, "w"))
    runtime_guard._audit_hook("os.remove", (media,))


def test_audit_hook_detects_write_modes_and_flags(layout, monkeypatch: pytest.MonkeyPatch) -> None:
    source, output, tools, media, _binary, _probe = layout
    policy = _policy(source, output, tools)
    monkeypatch.setattr(runtime_guard, "_ACTIVE_POLICIES", [policy])

    with pytest.raises(PermissionError):
        runtime_guard._audit_hook("open", (media, "w", 0))
    with pytest.raises(PermissionError):
        runtime_guard._audit_hook("open", (media, "a+", 0))
    with pytest.raises(PermissionError):
        runtime_guard._audit_hook("open", (media, None, os.O_WRONLY))

    # Read-only va yozuvsiz flaglar o'tadi.
    runtime_guard._audit_hook("open", (media, "r", 0))
    runtime_guard._audit_hook("open", (media, None, 0))
    runtime_guard._audit_hook("open", (output / "allowed.txt", "w", 0))


def test_audit_hook_covers_filesystem_events(layout, monkeypatch: pytest.MonkeyPatch) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    monkeypatch.setattr(runtime_guard, "_ACTIVE_POLICIES", [policy])

    for event in ("os.remove", "os.unlink", "os.rmdir", "os.mkdir"):
        with pytest.raises(PermissionError):
            runtime_guard._audit_hook(event, (media,))

    with pytest.raises(PermissionError):
        runtime_guard._audit_hook("os.rename", (media, output / "moved.mp4"))
    with pytest.raises(PermissionError):
        runtime_guard._audit_hook("os.replace", (output / "new.mp4", binary))

    for event in ("os.chmod", "os.chown", "os.utime", "os.truncate"):
        with pytest.raises(PermissionError):
            runtime_guard._audit_hook(event, (media,))

    # Bo'sh args yoki tanilmagan hodisa — jimgina o'tadi.
    runtime_guard._audit_hook("os.remove", ())
    runtime_guard._audit_hook("sys.getfilesystemencoding", ())


# --- _validate_tool orqali run_tool xato yo'llari ---------------------------


def test_run_tool_rejects_tool_outside_tools_root(layout) -> None:
    _source, _output, tools, _media, _binary, _probe = layout
    nested = tools / "sub"
    nested.mkdir()
    (nested / "ffmpeg.exe").write_bytes(b"nested")

    with pytest.raises(WriteDeniedError, match="tools papkasida emas"):
        runtime_guard.run_tool(nested / "ffmpeg.exe", ["-version"], tools_dir=tools)


def test_run_tool_rejects_missing_tool_binary(tmp_path: Path) -> None:
    empty = tmp_path / "empty-tools"
    empty.mkdir()

    with pytest.raises(WriteDeniedError, match="topilmadi"):
        runtime_guard.run_tool(empty / "ffmpeg.exe", ["-version"], tools_dir=empty)


def test_run_tool_rejects_policy_tools_dir_mismatch(layout) -> None:
    source, output, tools, _media, _binary, _probe = layout
    policy = _policy(source, output, tools)
    other = tools.parent / "other-tools"
    other.mkdir()
    (other / "ffmpeg.exe").write_bytes(b"other")

    with pytest.raises(WriteDeniedError, match="ProtectionPolicy"):
        runtime_guard.run_tool(other / "ffmpeg.exe", ["-version"], tools_dir=other, policy=policy)


def test_run_tool_rejects_string_args(layout) -> None:
    source, output, tools, _media, binary, _probe = layout
    policy = _policy(source, output, tools)

    with pytest.raises(WriteDeniedError, match="satrlar ro'yxati"):
        runtime_guard.run_tool(binary, "not-a-list", tools_dir=tools, policy=policy)  # type: ignore[arg-type]


def test_run_tool_rejects_empty_or_nul_arguments(layout) -> None:
    source, output, tools, _media, binary, _probe = layout
    policy = _policy(source, output, tools)

    with pytest.raises(WriteDeniedError, match="noto'g'ri"):
        runtime_guard.run_tool(binary, [], tools_dir=tools, policy=policy)
    with pytest.raises(WriteDeniedError, match="noto'g'ri"):
        runtime_guard.run_tool(binary, ["\x00"], tools_dir=tools, policy=policy)


def test_run_tool_version_probe_rejects_paths(pinned_layout) -> None:
    source, output, bin_dir, media = pinned_layout
    policy = _policy(source, output, bin_dir)
    pinned = load_pinned_tools(bin_dir)

    with pytest.raises(WriteDeniedError, match="Version probe"):
        runtime_guard.run_tool(
            bin_dir / "ffmpeg.exe",
            ["-version"],
            tools_dir=bin_dir,
            policy=policy,
            input_paths=(media,),
            pinned=pinned,
        )


# --- run_tool FFmpeg/FFprobe argument validatsiyasi ------------------------


def test_run_tool_media_call_requires_policy_and_inputs(layout) -> None:
    _source, output, tools, media, binary, _probe = layout
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="ProtectionPolicy shart"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(media), str(target)],
            tools_dir=tools,
            input_paths=(media,),
            output_path=target,
        )


def test_run_tool_rejects_input_missing_from_arguments(layout) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="Input argumentlarda yo'q"):
        runtime_guard.run_tool(
            binary,
            ["-i", "other.mp4", str(target)],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
            output_path=target,
        )


def test_run_tool_rejects_undeclared_ffmpeg_inputs(layout) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    extra = source / "clip2.mp4"
    extra.write_bytes(b"second")
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="aniq -i argumenti"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(extra), "-i", str(media), str(target)],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
            output_path=target,
        )


def test_run_tool_ffmpeg_requires_output_path(layout) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)

    with pytest.raises(WriteDeniedError, match="output_path aniq"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(media)],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
        )


def test_run_tool_rejects_output_absent_from_arguments(layout) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="output_path argumentlarda yo'q"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(media)],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
            output_path=target,
        )


def test_run_tool_rejects_input_reused_as_output(layout) -> None:
    source, output, tools, _media, binary, _probe = layout
    policy = _policy(source, output, tools)
    inout = output / "inout.mp4"
    inout.write_bytes(b"synthetic")

    with pytest.raises(WriteDeniedError, match="Input faylni output"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(inout), str(inout)],
            tools_dir=tools,
            policy=policy,
            input_paths=(inout,),
            output_path=inout,
        )


def test_run_tool_rejects_output_that_is_not_last_argument(layout) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="oxirgi argument"):
        runtime_guard.run_tool(
            binary,
            ["-i", str(media), str(target), "-extra"],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
            output_path=target,
        )


def test_run_tool_ffprobe_rejects_output_path(layout) -> None:
    source, output, tools, media, _binary, probe = layout
    policy = _policy(source, output, tools)
    target = output / "render.mp4"

    with pytest.raises(WriteDeniedError, match="FFprobe output_path"):
        runtime_guard.run_tool(
            probe,
            ["-i", str(media)],
            tools_dir=tools,
            policy=policy,
            input_paths=(media,),
            output_path=target,
        )


# --- Muvaffaqiyatli yo'l: pinned bo'lmagan spawn ---------------------------


def test_run_tool_spawns_valid_ffmpeg_without_pinned(layout, monkeypatch) -> None:
    source, output, tools, media, binary, _probe = layout
    policy = _policy(source, output, tools)
    target = output / "render.mp4"
    captured: dict[str, object] = {}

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
        input_paths=(media,),
        output_path=target,
    )

    assert result.returncode == 0
    # `_spawn` birinchi element sifatida tool yo'lini qo'yadi, keyin argv (boshi -n).
    assert captured["command"][1] == "-n"
    assert captured["shell"] is False


def test_run_tool_spawns_valid_ffprobe_without_output(layout, monkeypatch) -> None:
    source, output, tools, media, _binary, probe = layout
    policy = _policy(source, output, tools)
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr(runtime_guard.subprocess, "run", fake_run)
    result = runtime_guard.run_tool(
        probe, ["-i", str(media)], tools_dir=tools, policy=policy, input_paths=(media,)
    )

    assert result.returncode == 0
    # FFprobe uchun `-n` qo'shilmaydi va output_path talab qilinmaydi.
    assert captured["command"][1:] == ["-i", str(media)]
    assert captured["shell"] is False
