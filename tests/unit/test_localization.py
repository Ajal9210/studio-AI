from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor import localization


def test_uzbek_is_the_default_desktop_language(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    locale_dir = tmp_path / "locales"
    locale_dir.mkdir()
    (locale_dir / "uz.json").write_text(json.dumps({"hello": "Salom"}), encoding="utf-8")
    monkeypatch.setattr(localization, "_locale_roots", lambda: (locale_dir,))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))

    assert localization.available_languages() == ("uz",)
    assert localization.load_language() == "uz"
    assert localization.translate("hello", "uz") == "Salom"


def test_optional_language_packs_are_only_available_when_installed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    locale_dir = tmp_path / "locales"
    locale_dir.mkdir()
    (locale_dir / "uz.json").write_text(json.dumps({"hello": "Salom"}), encoding="utf-8")
    (locale_dir / "en.json").write_text(json.dumps({"hello": "Hello"}), encoding="utf-8")
    monkeypatch.setattr(localization, "_locale_roots", lambda: (locale_dir,))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))

    assert localization.available_languages() == ("uz", "en")
    localization.save_language("en")
    assert localization.load_language() == "en"
    assert localization.translate("hello") == "Hello"


def test_missing_translation_falls_back_to_uzbek(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    locale_dir = tmp_path / "locales"
    locale_dir.mkdir()
    (locale_dir / "uz.json").write_text(json.dumps({"hello": "Salom"}), encoding="utf-8")
    (locale_dir / "en.json").write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setattr(localization, "_locale_roots", lambda: (locale_dir,))

    assert localization.translate("hello", "en") == "Salom"
