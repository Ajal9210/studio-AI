"""``doctor`` uchun unit testlar — muhit tekshiruvlari (yozuvsiz, read-only)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import yaml

from wedding_editor import doctor
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import ConfigError
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.doctor import Check, has_failures, run_doctor

_PINNED_FFMPEG = b"ffmpeg-synthetic-payload"
_PINNED_FFPROBE = b"ffprobe-synthetic-payload"


def _make_pinned_pkg(tmp_path: Path) -> Path:
    pkg = tmp_path / "ffpkg"
    bin_dir = pkg / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "ffmpeg.exe").write_bytes(_PINNED_FFMPEG)
    (bin_dir / "ffprobe.exe").write_bytes(_PINNED_FFPROBE)
    (pkg / "VERSION.lock").write_text(
        yaml.safe_dump(
            {
                "version": "1.2.3-test",
                "source": "https://example.invalid/ffmpeg.zip",
                "pinned_at_utc": "2026-11-13",
                "binaries": {
                    "ffmpeg.exe": {
                        "size": len(_PINNED_FFMPEG),
                        "sha256": hashlib.sha256(_PINNED_FFMPEG).hexdigest(),
                    },
                    "ffprobe.exe": {
                        "size": len(_PINNED_FFPROBE),
                        "sha256": hashlib.sha256(_PINNED_FFPROBE).hexdigest(),
                    },
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return bin_dir


class TestAggregation:
    def test_ok_and_warn_are_not_failures(self) -> None:
        checks = [Check("a", "ok", ""), Check("b", "warn", ""), Check("c", "fail", "")]
        assert has_failures(checks) is True
        assert has_failures([Check("a", "ok", ""), Check("b", "warn", "")]) is False

    def test_run_doctor_returns_documented_checks(self) -> None:
        checks = run_doctor(AppConfig())
        names = {c.name for c in checks}
        assert {"OS", "Python", "FFmpeg", "FFprobe", "Kutubxonalar", "Disk"} <= names
        assert all(c.status in {"ok", "warn", "fail"} for c in checks)


class TestBinaryProbe:
    def test_missing_binary_fails(self, tmp_path: Path) -> None:
        check = doctor._probe_binary(tmp_path / "ffmpeg.exe", "FFmpeg")
        assert check.status == "fail"
        assert check.hint is not None

    def test_existing_pinned_ffmpeg_is_ok(self) -> None:
        cfg = AppConfig()
        if not cfg.ffmpeg_exe.is_file():
            return  # binar bo'lmasa bu test o'tkazib yuboriladi
        assert doctor._probe_binary(cfg.ffmpeg_exe, "FFmpeg").status == "ok"


class TestEnvironment:
    def test_python_check_passes_on_supported_version(self) -> None:
        assert doctor._check_python().status == "ok"

    def test_python_check_accepts_3_12_and_3_13_and_rejects_3_11(self, monkeypatch) -> None:
        monkeypatch.setattr(doctor.sys, "version_info", (3, 12, 8, "final", 0))
        assert doctor._check_python().status == "ok"
        monkeypatch.setattr(doctor.sys, "version_info", (3, 13, 2, "final", 0))
        assert doctor._check_python().status == "ok"
        monkeypatch.setattr(doctor.sys, "version_info", (3, 11, 9, "final", 0))
        assert doctor._check_python().status == "fail"

    def test_required_modules_are_installed(self) -> None:
        assert doctor._check_modules().status == "ok"

    def test_disk_check_reports_space(self, tmp_path: Path) -> None:
        check = doctor._check_disk(AppConfig(project_root=tmp_path))
        assert check.status in {"ok", "warn"}
        assert "GB" in check.detail


class TestPremiere:
    def test_missing_premiere_is_warning(self, monkeypatch) -> None:
        monkeypatch.setattr(doctor, "_find_premiere", lambda: None)
        assert doctor._check_premiere().status == "warn"

    def test_found_premiere_is_ok(self, monkeypatch, tmp_path: Path) -> None:
        monkeypatch.setattr(doctor, "_find_premiere", lambda: tmp_path / "Adobe Premiere Pro 2023")
        check = doctor._check_premiere()
        assert check.status == "ok"
        assert "2023" in check.detail


class TestProtection:
    def test_unset_output_is_warning(self) -> None:
        assert doctor._check_policy(AppConfig()).status == "warn"

    def test_missing_sources_is_warning(self, tmp_path: Path) -> None:
        cfg = AppConfig(output_root=tmp_path)
        assert doctor._check_policy(cfg).status == "warn"

    def test_valid_layout_is_ok(self, tmp_path: Path) -> None:
        src = tmp_path / "manba"
        out = tmp_path / "output"
        src.mkdir()
        out.mkdir()

        check = doctor._check_policy(AppConfig(source_roots=(src,), output_root=out))

        assert check.status == "ok"
        assert "id=" in check.detail

    def test_invalid_layout_fails(self, tmp_path: Path, monkeypatch) -> None:
        src = tmp_path / "manba"
        out = tmp_path / "output"
        src.mkdir()
        out.mkdir()

        def _boom(**_: object) -> None:
            raise ConfigError("layout buzilgan")

        monkeypatch.setattr(doctor, "build_policy", _boom)

        check = doctor._check_policy(AppConfig(source_roots=(src,), output_root=out))

        assert check.status == "fail"
        assert "layout buzilgan" in check.detail


class TestOutputRoot:
    def test_unset_is_warning(self) -> None:
        assert doctor._check_output_root(AppConfig()).status == "warn"

    def test_existing_directory_is_ok(self, tmp_path: Path) -> None:
        assert doctor._check_output_root(AppConfig(output_root=tmp_path)).status == "ok"

    def test_missing_directory_is_warning(self, tmp_path: Path) -> None:
        cfg = AppConfig(output_root=tmp_path / "hali_yoq")
        assert doctor._check_output_root(cfg).status == "warn"


class TestPinnedTools:
    def test_check_pinned_ok_for_valid_lock(self, tmp_path: Path) -> None:
        bin_dir = _make_pinned_pkg(tmp_path)
        check = doctor._check_pinned(AppConfig(tools_dir=bin_dir))
        assert check.status == "ok"
        assert "1.2.3-test" in check.detail

    def test_check_pinned_fails_without_lock(self, tmp_path: Path) -> None:
        bin_dir = tmp_path / "ffpkg" / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "ffmpeg.exe").write_bytes(_PINNED_FFMPEG)
        assert doctor._check_pinned(AppConfig(tools_dir=bin_dir)).status == "fail"

    def test_probe_binary_uses_pinned_seam(self, tmp_path: Path, monkeypatch) -> None:
        bin_dir = _make_pinned_pkg(tmp_path)
        pinned = load_pinned_tools(bin_dir)
        seen = {}

        def fake_run(*args, **kwargs):
            seen["pinned"] = kwargs.get("pinned")
            return subprocess.CompletedProcess(args[0], 0, "ffmpeg version 1.2.3-test", "")

        monkeypatch.setattr(doctor, "run_tool", fake_run)
        check = doctor._probe_binary(bin_dir / "ffmpeg.exe", "FFmpeg", pinned=pinned)
        assert check.status == "ok"
        assert seen["pinned"] is pinned

    def test_probe_binary_loads_pin_when_not_given(self, tmp_path: Path, monkeypatch) -> None:
        bin_dir = _make_pinned_pkg(tmp_path)

        def fake_run(*args, **kwargs):
            return subprocess.CompletedProcess(args[0], 0, "ffmpeg version 1.2.3-test", "")

        monkeypatch.setattr(doctor, "run_tool", fake_run)
        check = doctor._probe_binary(bin_dir / "ffmpeg.exe", "FFmpeg")
        assert check.status == "ok"
