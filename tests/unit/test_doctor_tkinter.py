"""``doctor`` ning Tkinter tekshiruvi uchun testlar (GUI tkinter'da yozilgan)."""

from __future__ import annotations

import sys
import tkinter
import tomllib
from pathlib import Path

import pytest

from wedding_editor import doctor
from wedding_editor.core.config import AppConfig
from wedding_editor.doctor import run_doctor

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TestTkinterCheck:
    def test_tkinter_is_available(self) -> None:
        check = doctor._check_tkinter()

        assert check.status == "ok"
        assert check.detail.startswith("tkinter ")
        assert check.hint is None

    def test_run_doctor_reports_tkinter(self) -> None:
        names = [c.name for c in run_doctor(AppConfig())]

        assert "Tkinter" in names

    def test_missing_tkinter_fails_with_clear_hint(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(sys.modules, "tkinter", None)

        check = doctor._check_tkinter()

        assert check.status == "fail"
        assert "import qilib bo'lmadi" in check.detail
        assert check.hint is not None
        assert "tkinter" in check.hint.lower()

    def test_broken_tcl_fails_with_clear_hint(self, monkeypatch: pytest.MonkeyPatch) -> None:
        def _boom() -> None:
            raise tkinter.TclError("no display name and no $DISPLAY environment variable")

        monkeypatch.setattr(tkinter, "Tcl", _boom)

        check = doctor._check_tkinter()

        assert check.status == "fail"
        assert "Tcl ishga tushmadi" in check.detail
        assert check.hint is not None
        assert "Tcl/Tk" in check.hint


class TestQtDependencyRemoved:
    def test_pyside6_is_not_required_by_doctor(self) -> None:
        assert "PySide6" not in doctor._REQUIRED_MODULES

    def test_required_modules_check_still_passes(self) -> None:
        assert doctor._check_modules().status == "ok"

    def test_pyproject_declares_no_qt_binding(self) -> None:
        pyproject = _PROJECT_ROOT / "pyproject.toml"
        assert pyproject.is_file()
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))

        runtime = [dep.lower() for dep in data["project"]["dependencies"]]
        dev = [dep.lower() for dep in data["dependency-groups"]["dev"]]

        assert not any(dep.startswith(("pyside6", "pyqt5", "pyqt6")) for dep in runtime)
        assert not any(dep.startswith("pytest-qt") for dep in dev)
