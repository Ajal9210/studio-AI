from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from wedding_editor.cloud.connector import (
    CloudConfig,
    CloudConnector,
    CloudConnectorError,
    DEFAULT_CLOUD_API_URL,
    desktop_capabilities,
)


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


def test_desktop_login_sends_credentials_only_to_auth_endpoint():
    captured = {}

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        captured["headers"] = dict(request.header_items())
        captured["timeout"] = timeout
        return FakeResponse(
            {"authenticated": True, "access_token": "issued-token", "token_type": "Bearer"}
        )

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = CloudConnector.login(
            "https://cloud.example", " USER@example.com ", "not-persisted-password"
        )

    assert result["access_token"] == "issued-token"
    assert captured["url"] == "https://cloud.example/api/v1/auth/desktop/login"
    assert captured["body"] == {
        "email": "user@example.com",
        "password": "not-persisted-password",
    }
    assert "Authorization" not in captured["headers"]


def test_desktop_login_rejects_insecure_remote_http():
    with pytest.raises(CloudConnectorError):
        CloudConnector.login("http://cloud.example", "user@example.com", "password")


def test_rejects_api_path_in_base_url_to_prevent_double_prefix():
    with pytest.raises(CloudConnectorError):
        CloudConnector(CloudConfig("https://cloud.example/api/v1", "test-token"))


def test_claim_task_uses_device_scoped_metadata_request():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    captured = {}

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"task": {"id": "task_123", "status": "running"}})

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = connector.claim_task("desktop-worker-0001")

    assert result["task"]["status"] == "running"
    assert captured["url"] == "https://cloud.example/api/v1/tasks/claim"
    assert captured["body"] == {"device_id": "desktop-worker-0001"}


def test_claim_task_sends_explicit_supported_task_types():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    captured = {}

    def fake_open(request, timeout):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"task": None})

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = connector.claim_task(
            "desktop-worker-0001", ["creative_plan", "audio_analysis"]
        )

    assert result == {"task": None}
    assert captured["body"] == {
        "device_id": "desktop-worker-0001",
        "supported_task_types": ["creative_plan", "audio_analysis"],
    }


def test_claim_task_sends_explicit_supported_profiles():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    captured = {}

    def fake_open(request, timeout):
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"task": None})

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = connector.claim_task(
            "desktop-worker-0001",
            ["creative_plan"],
            ["wedding_cinematic"],
        )

    assert result == {"task": None}
    assert captured["body"] == {
        "device_id": "desktop-worker-0001",
        "supported_task_types": ["creative_plan"],
        "supported_profiles": ["wedding_cinematic"],
    }


@pytest.mark.parametrize(
    "task_types",
    [[], ["unknown_task"], ["script", "script"]],
)
def test_claim_task_rejects_invalid_supported_task_types(task_types):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError):
        connector.claim_task("desktop-worker-0001", task_types)


@pytest.mark.parametrize(
    "profiles",
    [[], ["wedding_cinematic", "wedding_cinematic"], ["bad profile"], ["x"], ["a" * 65]],
)
def test_claim_task_rejects_invalid_supported_profiles(profiles):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError):
        connector.claim_task("desktop-worker-0001", supported_profiles=profiles)


def test_complete_task_rejects_local_paths_before_network_call():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError):
        connector.complete_task(
            "task_123",
            "desktop-worker-0001",
            {"result": {"source_path": "C:\\\\Media\\\\clip.mp4"}},
        )


def test_complete_task_posts_only_small_metadata():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    captured = {}

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse({"completed": True})

    with patch("urllib.request.urlopen", side_effect=fake_open):
        result = connector.complete_task(
            "task_123", "desktop-worker-0001", {"summary": "Plan ready", "duration_seconds": 30}
        )

    assert result["completed"] is True
    assert captured["url"] == "https://cloud.example/api/v1/tasks/task_123/complete"
    assert captured["body"]["device_id"] == "desktop-worker-0001"
    assert captured["body"]["result"]["summary"] == "Plan ready"



def test_desktop_capabilities_only_advertise_active_premiere_bridge():
    inactive = desktop_capabilities(premiere_bridge_active=False)
    active = desktop_capabilities(premiere_bridge_active=True)

    assert "premiere-bridge" not in inactive
    assert "premiere-bridge" in active
    assert set(inactive) <= set(active)
    assert len(active) == len(set(active))


def test_report_error_sends_only_privacy_filtered_fields():
    connector = CloudConnector(
        CloudConfig("https://cloud.example", "test-token", app_version="0.0.2")
    )
    captured = {}

    def fake_request(method, path, payload=None):
        captured["method"] = method
        captured["path"] = path
        captured["payload"] = payload
        return {"accepted": True}

    connector._request = fake_request
    fingerprint = "a" * 64
    result = connector.report_error(
        error_code="PROJECT_CREATE_FAILED",
        safe_message="Loyiha yaratish jarayonida xatolik yuz berdi.",
        action="project_create",
        fingerprint=fingerprint,
    )

    assert result == {"accepted": True}
    assert captured["method"] == "POST"
    assert captured["path"] == "/diagnostics/report"
    assert captured["payload"]["app_version"] == "0.0.2"
    assert captured["payload"]["error_code"] == "PROJECT_CREATE_FAILED"
    assert captured["payload"]["fingerprint"] == fingerprint
    assert not {"path", "traceback", "media", "project_name", "exception"} & set(captured["payload"])


def test_report_error_rejects_unfiltered_fingerprint():
    connector = CloudConnector(CloudConfig("https://cloud.example", "test-token"))
    with pytest.raises(CloudConnectorError):
        connector.report_error(
            error_code="PROJECT_CREATE_FAILED",
            safe_message="Safe",
            action="project_create",
            fingerprint="C:\\Users\\private",
        )



def test_cloud_api_endpoint_is_discovered_without_user_input(monkeypatch):
    monkeypatch.delenv("STUDIO_AI_CLOUD_URL", raising=False)
    config = CloudConfig.from_environment()
    assert config.base_url == DEFAULT_CLOUD_API_URL


def test_cloud_api_endpoint_can_be_overridden_by_release_configuration(monkeypatch):
    monkeypatch.setenv("STUDIO_AI_CLOUD_URL", "https://cloud.example")
    config = CloudConfig.from_environment()
    assert config.base_url == "https://cloud.example"



def test_get_license_returns_selected_feature_metadata():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    captured = {}

    def fake_request(method, path, payload=None):
        captured.update(method=method, path=path, payload=payload)
        return {
            "plan_code": "starter",
            "subscription_status": "free",
            "selected_features": ["media_analyzer"],
            "slot_limit": 3,
        }

    connector._request = fake_request
    result = connector.get_license()

    assert result["selected_features"] == ["media_analyzer"]
    assert captured == {"method": "GET", "path": "/licenses/me", "payload": None}



def test_cloud_api_discovery_uses_public_well_known_document(monkeypatch):
    class DiscoveryResponse(FakeResponse):
        def __init__(self):
            self.payload = json.dumps({
                "schema": "studio-ai-cloud-discovery/1",
                "api_base_url": "https://api.discovered.example",
            }).encode("utf-8")

    captured = {}

    def fake_open(request, timeout):
        captured["url"] = request.full_url
        captured["timeout"] = timeout
        return DiscoveryResponse()

    monkeypatch.delenv("STUDIO_AI_CLOUD_URL", raising=False)
    with patch("urllib.request.urlopen", side_effect=fake_open):
        assert CloudConnector.discover_base_url() == "https://api.discovered.example"
    assert captured["url"].endswith("/.well-known/studio-ai.json")


def test_cloud_api_discovery_prefers_release_override(monkeypatch):
    monkeypatch.setenv("STUDIO_AI_CLOUD_URL", "https://release-api.example")
    with patch("urllib.request.urlopen") as open_url:
        assert CloudConnector.discover_base_url() == "https://release-api.example"
    open_url.assert_not_called()


def test_cloud_api_discovery_falls_back_to_pinned_endpoint(monkeypatch):
    monkeypatch.delenv("STUDIO_AI_CLOUD_URL", raising=False)
    with patch("urllib.request.urlopen", side_effect=OSError("offline")):
        assert CloudConnector.discover_base_url() == DEFAULT_CLOUD_API_URL


@pytest.mark.parametrize(
    "metadata",
    [
        {"relative_path": "clip.mp4"},
        {"Relative Path": "clip.mp4"},
        {"source-path": "../private/clip.mp4"},
        {"file URI": "file:///private/clip.mp4"},
        {"nested": {"media-uri": "file://server/share/clip.mp4"}},
        {"Folder Path": "../private"},
        {"Directory": "private"},
        {"file-name": "clip.mp4"},
        {"asset_path": "clip.mp4"},
        {"media_filename": "clip.mp4"},
        {"source_file_name": "clip.mp4"},
        {"export_uri": "studio-export"},
        {"nested": {"preview_output_path": "preview.mp4"}},
    ],
)
def test_complete_task_rejects_normalized_local_file_keys_before_network_call(
    metadata,
):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with patch("urllib.request.urlopen") as open_url:
        with pytest.raises(CloudConnectorError):
            connector.complete_task("task_123", "desktop-worker-0001", metadata)
    open_url.assert_not_called()


@pytest.mark.parametrize(
    "value",
    [
        "file:///C:/Users/private/clip.mp4",
        "file://server/share/clip.mp4",
        r"C:\Users\private\clip.mp4",
        r"\\server\share\clip.mp4",
        "/home/private/clip.mp4",
        "safe-prefix file:///private/clip.mp4",
    ],
)
def test_complete_task_rejects_local_paths_and_file_uris_before_network_call(value):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with patch("urllib.request.urlopen") as open_url:
        with pytest.raises(CloudConnectorError):
            connector.complete_task(
                "task_123", "desktop-worker-0001", {"summary": value}
            )
    open_url.assert_not_called()


def test_complete_task_rejects_non_string_metadata_keys_before_network_call():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with patch("urllib.request.urlopen") as open_url:
        with pytest.raises(CloudConnectorError):
            connector.complete_task(
                "task_123", "desktop-worker-0001", {1: "not-json-schema"}
            )
    open_url.assert_not_called()

