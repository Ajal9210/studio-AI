from __future__ import annotations

import threading
from collections.abc import Mapping
from typing import Any

import pytest

from wedding_editor.cloud.connector import CloudConnectorError
from wedding_editor.cloud.worker import (
    SUPPORTED_TASK_TYPES,
    CloudTaskEnvelope,
    DesktopCloudWorker,
    WorkerCycleResult,
)


class FakeConnector:
    def __init__(self, task: dict[str, Any] | None = None) -> None:
        self.task = task
        self.claimed_types: list[str] | None = None
        self.claimed_profiles: list[str] | None = None
        self.completed: list[tuple[str, str, Mapping[str, Any]]] = []
        self.failed: list[tuple[str, str, str]] = []
        self.get_task_calls = 0
        self.claim_error = False
        self.complete_error = False

    def claim_task(
        self,
        device_id: str,
        supported_task_types: list[str] | None = None,
        supported_profiles: list[str] | None = None,
    ) -> dict[str, Any]:
        self.claimed_types = supported_task_types
        self.claimed_profiles = supported_profiles
        if self.claim_error:
            raise CloudConnectorError("offline")
        if self.task is None:
            return {"task": None}
        task_type = self.task.get("task_type")
        profile = self.task.get("profile")
        if (
            supported_task_types
            and isinstance(task_type, str)
            and task_type not in supported_task_types
        ):
            return {"task": None}
        if supported_profiles and profile not in supported_profiles:
            return {"task": None}
        task = dict(self.task)
        self.task["status"] = "running"
        task["status"] = "running"
        return {"task": task}

    def get_task(self, task_id: str) -> dict[str, Any]:
        self.get_task_calls += 1
        if self.task is None:
            raise CloudConnectorError("missing")
        return {"id": task_id, "status": self.task.get("status", "running")}

    def complete_task(
        self, task_id: str, device_id: str, result: Mapping[str, Any]
    ) -> dict[str, Any]:
        if self.complete_error:
            raise CloudConnectorError("offline")
        self.completed.append((task_id, device_id, result))
        return {"completed": True}

    def fail_task(self, task_id: str, device_id: str, error: str) -> dict[str, Any]:
        self.failed.append((task_id, device_id, error))
        if self.task is not None:
            self.task["status"] = "cancelled" if "cancelled" in error else "failed"
        return {"failed": True}


def task(**updates: Any) -> dict[str, Any]:
    value = {
        "id": "task_123",
        "task_type": "script",
        "profile": "wedding_v1",
        "prompt": "Create a short outline",
        "options": {"language": "uz"},
        "status": "queued",
    }
    value.update(updates)
    return value


def handler(
    envelope: CloudTaskEnvelope, cancellation: Any
) -> Mapping[str, Any]:
    assert envelope.task_id == "task_123"
    cancellation.raise_if_cancelled()
    return {"summary": "Outline ready"}


def worker(
    connector: FakeConnector,
    handlers: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> DesktopCloudWorker:
    kwargs.setdefault("supported_profiles", ["wedding_v1"])
    return DesktopCloudWorker(
        connector,
        "desktop-worker-0001",
        handlers if handlers is not None else {"script": handler},
        **kwargs,
    )


def test_empty_handler_registry_is_dormant_and_never_claims():
    connector = FakeConnector(task())
    instance = worker(connector, {})
    assert instance.enabled is False
    assert instance.run_once().status == "disabled"
    assert connector.claimed_types is None


def test_worker_claims_only_registered_types_and_completes_metadata():
    connector = FakeConnector(task())
    result = worker(connector).run_once()
    assert result.status == "completed"
    assert connector.claimed_types == ["script"]
    assert connector.claimed_profiles == ["wedding_v1"]
    assert connector.completed == [
        ("task_123", "desktop-worker-0001", {"summary": "Outline ready"})
    ]


def test_worker_does_not_claim_unregistered_task_type():
    connector = FakeConnector(task(task_type="media_analysis"))
    result = worker(connector).run_once()
    assert result.status == "idle"
    assert connector.claimed_types == ["script"]
    assert connector.completed == []


def test_worker_does_not_claim_unregistered_profile():
    connector = FakeConnector(task(profile="event_documentary"))
    result = worker(connector).run_once()
    assert result.status == "idle"
    assert connector.claimed_profiles == ["wedding_v1"]
    assert connector.completed == []


def test_worker_requires_profiles_for_enabled_handlers():
    connector = FakeConnector()
    with pytest.raises(ValueError, match="profile allowlist"):
        DesktopCloudWorker(connector, "desktop-worker-0001", {"script": handler})


@pytest.mark.parametrize(
    "profiles",
    [[], ["wedding_v1", "wedding_v1"], ["bad profile"], ["x"]],
)
def test_worker_rejects_invalid_profile_allowlists(profiles):
    connector = FakeConnector()
    with pytest.raises(ValueError):
        DesktopCloudWorker(
            connector,
            "desktop-worker-0001",
            {"script": handler},
            supported_profiles=profiles,
        )


def test_handler_exception_is_reported_without_exception_details():
    connector = FakeConnector(task())

    def broken(_envelope: CloudTaskEnvelope, _token: Any) -> Mapping[str, Any]:
        raise RuntimeError("C:\\Users\\private\\secret.mp4")

    result = worker(connector, {"script": broken}).run_once()
    assert result.status == "failed"
    assert connector.failed == [
        ("task_123", "desktop-worker-0001", "Task handler failed.")
    ]


def test_local_stop_during_handler_exits_without_completing_or_failing_task():
    connector = FakeConnector(task())
    handler_started = threading.Event()
    release_handler = threading.Event()

    def cooperative(
        _envelope: CloudTaskEnvelope, cancellation: Any
    ) -> Mapping[str, Any]:
        handler_started.set()
        assert release_handler.wait(2.0)
        cancellation.raise_if_cancelled(force=True)
        return {"summary": "Should not be submitted"}

    instance = worker(connector, {"script": cooperative})
    worker_thread = threading.Thread(target=instance.run_forever)
    worker_thread.start()

    assert handler_started.wait(1.0)
    instance.stop()
    release_handler.set()
    worker_thread.join(1.0)

    assert not worker_thread.is_alive()
    assert connector.completed == []
    assert connector.failed == []


def test_cancel_request_is_cooperative_and_terminal():
    connector = FakeConnector(task())

    def cancelled(_envelope: CloudTaskEnvelope, _token: Any) -> Mapping[str, Any]:
        connector.task["status"] = "cancel_requested"
        _token.raise_if_cancelled(force=True)
        return {"never": "reached"}

    result = worker(connector, {"script": cancelled}).run_once()
    assert result.status == "cancelled"
    assert connector.completed == []
    assert connector.failed == [
        ("task_123", "desktop-worker-0001", "Task cancelled by user.")
    ]


@pytest.mark.parametrize(
    "bad_result",
    [
        {"source_path": "C:\\Media\\clip.mp4"},
        {"nested": {"file_name": "clip.mp4"}},
        {"value": "/Users/person/video.mp4"},
        {"bytes": b"media"},
        {"asset_path": "synthetic-clip"},
        {"media_filename": "synthetic-clip.mp4"},
        {"reference": "file:///Users/test-user/synthetic-clip.mp4"},
        {"reference": "file://C:/Users/test-user/synthetic-clip.mp4"},
        {"reference": "FILE:/home/test-user/synthetic-clip.wav"},
        {"summary": "Diagnostic at C:\\Users\\test-user\\private.mp4"},
        {"details": "cache=/Users/test-user/private.mov"},
        {"note": "UNC location \\\\server\\share\\clip.wav"},
    ],
)
def test_local_paths_and_media_payloads_never_reach_cloud(bad_result):
    connector = FakeConnector(task())

    def unsafe(_envelope: CloudTaskEnvelope, _token: Any) -> Mapping[str, Any]:
        return bad_result

    result = worker(connector, {"script": unsafe}).run_once()
    assert result.status == "failed"
    assert connector.completed == []
    assert connector.failed[0][2] == "Task handler failed."



@pytest.mark.parametrize(
    "bad_result",
    [
        {"access_token": "synthetic-token"},
        {"refresh_token": "synthetic-token"},
        {"accessToken": "synthetic-token"},
        {"refreshToken": "synthetic-token"},
        {"sessionToken": "synthetic-token"},
        {"api_key": "synthetic-key"},
        {"apiKey": "synthetic-key"},
        {"privateKey": "synthetic-private-key"},
        {"password": "synthetic-password"},
        {"secret": "synthetic-secret"},
        {"credential": "synthetic-credential"},
        {"nested": {"authorization": "Bearer synthetic-token"}},
        {"items": [{"auth_token": "synthetic-token"}]},
        {"private_key": "synthetic-private-key"},
    ],
)
def test_sensitive_credentials_never_reach_cloud(bad_result):
    connector = FakeConnector(task())

    def unsafe(_envelope: CloudTaskEnvelope, _token: Any) -> Mapping[str, Any]:
        return bad_result

    result = worker(connector, {"script": unsafe}).run_once()
    assert result.status == "failed"
    assert connector.completed == []
    assert connector.failed[0][2] == "Task handler failed."


def test_safe_metadata_keys_remain_allowed():
    connector = FakeConnector(task())

    def safe(_envelope: CloudTaskEnvelope, _token: Any) -> Mapping[str, Any]:
        return {"summary": "Ready", "token_count": 3, "secretary_name": "Not a credential"}

    result = worker(connector, {"script": safe}).run_once()
    assert result.status == "completed"
    assert connector.completed[0][2] == {
        "summary": "Ready", "token_count": 3, "secretary_name": "Not a credential"
    }

def test_malformed_claimed_task_is_failed_without_handler_dispatch():
    class MalformedClaimConnector(FakeConnector):
        def claim_task(
            self,
            device_id: str,
            supported_task_types: list[str] | None = None,
            supported_profiles: list[str] | None = None,
        ) -> dict[str, Any]:
            self.claimed_types = supported_task_types
            self.claimed_profiles = supported_profiles
            assert self.task is not None
            claimed = dict(self.task)
            claimed["status"] = "running"
            self.task["status"] = "running"
            return {"task": claimed}

    connector = MalformedClaimConnector(task(profile="../unsafe"))
    result = worker(connector).run_once()
    assert result.status == "rejected"
    assert connector.completed == []
    assert connector.failed == [
        ("task_123", "desktop-worker-0001", "Cloud task metadata is invalid.")
    ]


def test_unhashable_task_type_is_rejected_without_dispatch():
    connector = FakeConnector(task(task_type=["script"]))
    result = worker(connector).run_once()
    assert result.status == "rejected"
    assert connector.completed == []
    assert connector.failed == [
        ("task_123", "desktop-worker-0001", "Cloud task metadata is invalid.")
    ]


def test_offline_claim_requests_retry_without_claiming_or_failing_a_task():
    connector = FakeConnector(task())
    connector.claim_error = True
    result = worker(connector).run_once()
    assert result.status == "retry"
    assert connector.failed == []
    assert connector.completed == []


def test_lost_connection_during_completion_does_not_report_success():
    connector = FakeConnector(task())
    connector.complete_error = True
    result = worker(connector).run_once()
    assert result.status == "retry"
    assert connector.failed == []


def test_stop_event_prevents_claim():
    connector = FakeConnector(task())
    stop_event = threading.Event()
    stop_event.set()
    result = worker(connector, stop_event=stop_event).run_once()
    assert result.status == "stopped"
    assert connector.claimed_types is None


def test_worker_rejects_unknown_handler_type_and_invalid_timing():
    connector = FakeConnector()
    with pytest.raises(ValueError):
        worker(connector, {"arbitrary_command": handler})
    with pytest.raises(ValueError):
        DesktopCloudWorker(connector, "desktop-worker-0001", {"script": handler}, poll_interval=0.1)


def test_supported_task_types_are_fixed_and_known():
    assert {
        "creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"
    } == SUPPORTED_TASK_TYPES


def test_run_forever_retries_unexpected_cycle_errors_with_bounded_backoff():
    instance = worker(FakeConnector(), poll_interval=1.0, max_backoff=4.0)
    attempts = 0
    delays: list[float] = []

    def fail_then_stop():
        nonlocal attempts
        attempts += 1
        if attempts <= 3:
            raise RuntimeError("C:\\Users\\private\\secret.mp4")
        return WorkerCycleResult("stopped")

    instance.run_once = fail_then_stop
    instance._wait = delays.append
    instance.run_forever()

    assert attempts == 4
    assert delays == [1.0, 2.0, 4.0]


def test_worker_rechecks_entitlement_before_first_cloud_claim():
    connector = FakeConnector(task())
    checks: list[bool] = []

    def denied() -> bool:
        checks.append(True)
        return False

    instance = worker(connector, authorization_check=denied)

    assert instance.run_once().status == "stopped"
    assert checks == [True]
    assert connector.claimed_types is None
    assert connector.completed == []


def test_worker_stops_when_periodic_entitlement_recheck_fails():
    connector = FakeConnector(task())
    decisions = iter((True, False))
    instance = worker(
        connector,
        authorization_check=lambda: next(decisions),
        authorization_interval=1.0,
    )

    assert instance.run_once().status == "completed"
    assert connector.completed
    instance._last_authorization_check = -1.0

    assert instance.run_once().status == "stopped"
    assert instance._stop_event.is_set()
    assert len(connector.completed) == 1


def test_worker_fails_closed_when_entitlement_recheck_raises():
    connector = FakeConnector(task())

    def broken_check() -> bool:
        raise RuntimeError("private license detail")

    instance = worker(connector, authorization_check=broken_check)

    assert instance.run_once().status == "stopped"
    assert connector.claimed_types is None
    assert connector.completed == []
