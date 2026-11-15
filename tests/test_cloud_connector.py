from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from wedding_editor.cloud.connector import CloudConfig, CloudConnector, CloudConnectorError


class FakeResponse:
    def __init__(self, payload: dict):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit: int):
        return self.payload


def test_register_sends_metadata_only_and_bearer_token():
    connector = CloudConnector(CloudConfig("https://cloud.example", "test-token"))
    captured = {}

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse({"registered": True})

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = connector.register_device("device-12345678", ["media-analysis", "premiere-bridge"])

    assert result == {"registered": True}
    assert captured["url"] == "https://cloud.example/api/v1/devices/register"
    assert captured["headers"]["Authorization"] == "Bearer test-token"
    assert captured["body"]["device_id"] == "device-12345678"
    assert "media_path" not in captured["body"]
    assert "file" not in captured["body"]


def test_rejects_plain_http_for_non_local_cloud():
    with pytest.raises(CloudConnectorError):
        CloudConnector(CloudConfig("http://cloud.example", "token"))


def test_allows_local_development_http():
    connector = CloudConnector(CloudConfig("http://127.0.0.1:8000", "token"))
    assert connector._base_url == "http://127.0.0.1:8000"


def test_rejects_invalid_device_id_before_network_call():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError):
        connector.register_device("C:\\Users\\someone\\Videos")
