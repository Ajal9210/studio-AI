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
