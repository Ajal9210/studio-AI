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


@pytest.mark.parametrize(
    "task_types",
    [[], ["unknown_task"], ["script", "script"]],
)
def test_claim_task_rejects_invalid_supported_task_types(task_types):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError):
        connector.claim_task("desktop-worker-0001", task_types)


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

    assert inactive == []
    assert active == ["premiere-bridge"]
    # The GUI has no active Cloud task worker, so it must not advertise
    # local-only media/render features as Cloud-executable capabilities.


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


@pytest.mark.parametrize("timeout", [0, -1, 61, float("inf"), float("nan")])
def test_cloud_config_rejects_invalid_timeouts(timeout):
    with pytest.raises(CloudConnectorError):
        CloudConnector(CloudConfig("https://cloud.example", "token", timeout_seconds=timeout))


@pytest.mark.parametrize("base_url", [
    "https://cloud.example:99999", "https://",
    "https://user:pass@cloud.example", "https://cloud.example/path",
])
def test_cloud_config_rejects_malformed_origins(base_url):
    with pytest.raises(CloudConnectorError):
        CloudConnector(CloudConfig(base_url, "token"))


def test_cloud_config_rejects_header_injection_in_app_version():
    with pytest.raises(CloudConnectorError):
        CloudConnector(CloudConfig("https://cloud.example", "token", app_version="1.0\\r\\nX-Evil: yes"))


def test_fail_task_rejects_local_paths_before_network_call():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError, match="lokal fayl"):
        connector.fail_task("task_123", "desktop-worker-0001", "Failed at C:\\Users\\private\\clip.mp4")


def test_fail_task_rejects_file_uri_before_network_call():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError, match="lokal fayl"):
        connector.fail_task("task_123", "desktop-worker-0001", "file:///home/user/private.mov")


@pytest.mark.parametrize("bad_number", [float("nan"), float("inf"), float("-inf")])
def test_complete_task_rejects_non_finite_json_numbers(bad_number):
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    with pytest.raises(CloudConnectorError, match="NaN"):
        connector.complete_task("task_123", "desktop-worker-0001", {"score": bad_number})


def test_metadata_rejects_keys_that_collide_after_length_limit():
    connector = CloudConnector(CloudConfig("https://cloud.example", "token"))
    prefix = "k" * 128
    with pytest.raises(CloudConnectorError, match="takroriy"):
        connector.complete_task("task_123", "desktop-worker-0001", {prefix + "a": 1, prefix + "b": 2})
