from __future__ import annotations

from pathlib import Path

from wedding_editor.cloud.session import CloudSessionStore


def test_diagnostic_upload_consent_defaults_to_false_and_round_trips(tmp_path: Path) -> None:
    store = CloudSessionStore(tmp_path)

    assert store.load_settings().get("diagnostics_upload_consent") is None

    store.save_settings({"base_url": "https://cloud.example", "device_id": "studio-test-device"})
    assert store.load_settings()["diagnostics_upload_consent"] is False

    store.save_settings(
        {
            "base_url": "https://cloud.example",
            "device_id": "studio-test-device",
            "diagnostics_upload_consent": True,
        }
    )
    assert store.load_settings()["diagnostics_upload_consent"] is True


def test_invalid_diagnostic_consent_value_fails_closed(tmp_path: Path) -> None:
    store = CloudSessionStore(tmp_path)
    store.save_settings({"diagnostics_upload_consent": "yes"})

    assert store.load_settings()["diagnostics_upload_consent"] is False
