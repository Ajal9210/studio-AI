from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from wedding_editor.cloud import session


def test_token_is_protected_and_round_trips(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    with (
        patch(
            "wedding_editor.cloud.session._protect",
            side_effect=lambda value: b"encrypted:" + value[::-1],
        ),
        patch(
            "wedding_editor.cloud.session._unprotect", side_effect=lambda value: value[10:][::-1]
        ),
    ):
        store.save_token("secret-access-token")
        raw = store.token_path.read_bytes()
        assert b"secret-access-token" not in raw
        assert store.load_token() == "secret-access-token"
        store.clear_token()
        assert store.load_token() is None


def test_unknown_token_file_format_fails_closed(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    store.token_path.write_bytes(b"plaintext-token")
    with pytest.raises(session.TokenStoreError):
        store.load_token()


def test_device_id_is_stable_and_settings_do_not_contain_tokens(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    first = store.load_or_create_device_id()
    second = store.load_or_create_device_id()
    assert first == second
    assert first.startswith("studio-")
    store.save_settings({"base_url": "https://cloud.example", "device_id": first})
    assert "access_token" not in store.settings_path.read_text(encoding="utf-8")


def test_save_session_updates_token_and_settings_without_storing_plaintext(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    with (
        patch(
            "wedding_editor.cloud.session._protect",
            side_effect=lambda value: b"encrypted:" + value[::-1],
        ),
        patch(
            "wedding_editor.cloud.session._unprotect", side_effect=lambda value: value[10:][::-1]
        ),
    ):
        store.save_token("old-access-token")
        store.save_session(
            "new-access-token",
            {
                "base_url": "https://new-cloud.example",
                "device_id": "studio-device-0001",
                "diagnostics_upload_consent": True,
            },
        )
        settings, token = store.load_session()
        assert token == "new-access-token"
        assert settings["base_url"] == "https://new-cloud.example"
        assert settings["diagnostics_upload_consent"] is True
        assert b"new-access-token" not in store.token_path.read_bytes()

        store.save_session(
            None,
            {
                "base_url": "https://updated-cloud.example",
                "device_id": "studio-device-0001",
            },
        )
        settings, token = store.load_session()
        assert token == "new-access-token"
        assert settings["base_url"] == "https://updated-cloud.example"


def test_save_session_restores_previous_token_when_settings_write_fails(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    with (
        patch(
            "wedding_editor.cloud.session._protect",
            side_effect=lambda value: b"encrypted:" + value[::-1],
        ),
        patch(
            "wedding_editor.cloud.session._unprotect", side_effect=lambda value: value[10:][::-1]
        ),
    ):
        old_settings = {
            "base_url": "https://old-cloud.example",
            "device_id": "studio-device-0001",
        }
        store.save_token("old-access-token")
        store.save_settings(old_settings)
        old_token_bytes = store.token_path.read_bytes()
        old_settings_bytes = store.settings_path.read_bytes()
        atomic_write = store._atomic_write

        def fail_settings_write(path, payload):
            if path == store.settings_path:
                raise session.TokenStoreError("injected settings write failure")
            atomic_write(path, payload)

        with patch.object(store, "_atomic_write", side_effect=fail_settings_write):
            with pytest.raises(session.TokenStoreError):
                store.save_session(
                    "new-access-token",
                    {
                        "base_url": "https://new-cloud.example",
                        "device_id": "studio-device-0001",
                    },
                )

        assert store.token_path.read_bytes() == old_token_bytes
        assert store.settings_path.read_bytes() == old_settings_bytes
        settings, token = store.load_session()
        assert token == "old-access-token"
        assert settings["base_url"] == "https://old-cloud.example"
