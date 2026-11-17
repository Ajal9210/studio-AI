"""Uzbek-first desktop localization with optional installed language packs."""

from __future__ import annotations

import json
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

_LANGUAGE_NAMES = {"uz": "O‘zbekcha", "en": "English", "ru": "Русский"}
_LANGUAGE_ORDER = ("uz", "en", "ru")


def _locale_roots() -> tuple[Path, ...]:
    roots: list[Path] = []
    executable = Path(sys.executable).resolve().parent / "locales"
    roots.append(executable)
    meipass = getattr(sys, "_MEIPASS", None)
    if isinstance(meipass, str):
        roots.append(Path(meipass) / "locales")
    roots.append(Path(__file__).resolve().parents[2] / "locales")
    return tuple(dict.fromkeys(roots))


def _settings_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    return base / "StudioAI" / "Settings" / "language.json"


def available_languages() -> tuple[str, ...]:
    installed = {
        code
        for root in _locale_roots()
        for code in _LANGUAGE_ORDER
        if (root / f"{code}.json").is_file()
    }
    return tuple(code for code in _LANGUAGE_ORDER if code in installed)


def language_label(code: str) -> str:
    return _LANGUAGE_NAMES.get(code, _LANGUAGE_NAMES["uz"])


def language_code_for_label(label: str) -> str | None:
    return next((code for code, name in _LANGUAGE_NAMES.items() if name == label), None)


def load_language() -> str:
    try:
        payload = json.loads(_settings_path().read_text(encoding="utf-8"))
        code = payload.get("language") if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError):
        code = None
    installed = available_languages()
    return code if isinstance(code, str) and code in installed else "uz"


def save_language(code: str) -> None:
    if code not in available_languages():
        raise ValueError(f"Language pack is not installed: {code}")
    path = _settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"language": code}, ensure_ascii=False),
        encoding="utf-8",
    )
    os.replace(temporary, path)


@lru_cache(maxsize=3)
def _catalog(code: str) -> dict[str, Any]:
    for root in _locale_roots():
        path = root / f"{code}.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            return payload
    if code != "uz":
        return _catalog("uz")
    return {}


def translate(key: str, language: str | None = None) -> str:
    code = language or load_language()
    value = _catalog(code).get(key)
    if isinstance(value, str):
        return value
    fallback = _catalog("uz").get(key)
    return fallback if isinstance(fallback, str) else key
