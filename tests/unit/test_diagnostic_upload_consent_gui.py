from __future__ import annotations

from pathlib import Path

import wedding_editor.gui as gui


class _Store:
    def __init__(self, data_dir: Path, consent: bool) -> None:
        self.data_dir = data_dir
        self.consent = consent

    def load_settings(self) -> dict[str, object]:
        return {"diagnostics_upload_consent": self.consent}

    def load_token(self) -> str:
        return "test-token"

    def load_session(self) -> tuple[dict[str, object], str]:
        return self.load_settings(), self.load_token()


def test_diagnostic_report_stays_local_without_explicit_consent(
    tmp_path: Path, monkeypatch
) -> None:
    started: list[object] = []

    class _Thread:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

        def start(self) -> None:
            started.append(self.kwargs)

    monkeypatch.setattr(gui.threading, "Thread", _Thread)
    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_session_store = _Store(tmp_path, False)

    window._report_safe_diagnostic("TEST_ERROR", "unit_test")

    assert list((tmp_path / "diagnostics").glob("*.json"))
    assert started == []


def test_diagnostic_report_upload_requires_explicit_consent(
    tmp_path: Path, monkeypatch
) -> None:
    started: list[object] = []

    class _Thread:
        def __init__(self, **kwargs) -> None:
            self.kwargs = kwargs

        def start(self) -> None:
            started.append(self.kwargs)

    monkeypatch.setattr(gui.threading, "Thread", _Thread)
    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_session_store = _Store(tmp_path, True)

    window._report_safe_diagnostic("TEST_ERROR", "unit_test")

    assert len(started) == 1
    assert started[0]["name"] == "studio-error-report"


def test_diagnostic_queue_flush_is_blocked_without_consent(
    tmp_path: Path, monkeypatch
) -> None:
    class _StoreWithoutConsent:
        data_dir = tmp_path

        def load_settings(self) -> dict[str, object]:
            return {"diagnostics_upload_consent": False}

    def unexpected_connector(*_args, **_kwargs):
        raise AssertionError("Cloud connector must not be created without consent")

    monkeypatch.setattr(gui, "CloudConnector", unexpected_connector)
    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_session_store = _StoreWithoutConsent()

    window._flush_diagnostic_queue("https://cloud.example", "test-token")
