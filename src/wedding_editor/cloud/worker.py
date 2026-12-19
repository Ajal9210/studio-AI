"""Dormant, metadata-only Cloud Worker state machine.

The worker is deliberately not started by the GUI. It can only claim task
types for which an explicit handler is injected, and an empty handler registry
never contacts Cloud. Handlers must be deterministic/idempotent and must not
mutate original media or invoke external AI providers.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from .connector import CloudConnectorError

SUPPORTED_TASK_TYPES = frozenset(
    {"creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"}
)
_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_PROFILE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_LOCAL_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\[^\\/\s]+[\\/]|/(?:Users|home|mnt|Volumes)/)", re.I)
_FILE_URI = re.compile(r"(?i)\bfile:(?://)?")
_FORBIDDEN_KEYS = frozenset(
    {
        "file_path", "media_path", "absolute_path", "filename", "file_name",
        "media_bytes", "file_bytes", "binary", "thumbnail", "project_file",
        "source_path", "output_path", "local_path", "relative_path", "folder_path",
        "directory", "file_uri", "media_uri", "source_uri", "local_uri",
    }
)


class WorkerConnector(Protocol):
    """Small connector surface required by the worker."""

    def claim_task(
        self,
        device_id: str,
        supported_task_types: list[str] | None = None,
        supported_profiles: list[str] | None = None,
    ) -> dict[str, Any]: ...

    def get_task(self, task_id: str) -> dict[str, Any]: ...

    def complete_task(
        self, task_id: str, device_id: str, result: Mapping[str, Any]
    ) -> dict[str, Any]: ...

    def fail_task(self, task_id: str, device_id: str, error: str) -> dict[str, Any]: ...


@dataclass(frozen=True, slots=True)
class CloudTaskEnvelope:
    task_id: str
    task_type: str
    profile: str
    prompt: str
    options: Mapping[str, Any]


class WorkerCancelledError(Exception):
    """Raised by a cooperative handler after a user cancellation request."""


class WorkerStopRequestedError(Exception):
    """Raised when local application shutdown interrupts an active task."""


class WorkerProtocolError(ValueError):
    """Raised when a Cloud task or handler result violates the metadata contract."""


class CancellationToken:
    """Cooperative cancellation probe backed by the task status endpoint."""

    def __init__(
        self,
        connector: WorkerConnector,
        task_id: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        minimum_poll_interval: float = 2.0,
        stop_event: threading.Event | None = None,
    ) -> None:
        self._connector = connector
        self._task_id = task_id
        self._stop_event = stop_event
        self._clock = clock
        self._minimum_poll_interval = minimum_poll_interval
        self._last_check = float("-inf")
        self._cancelled = False

    def raise_if_cancelled(self, *, force: bool = False) -> None:
        if self._stop_event is not None and self._stop_event.is_set():
            raise WorkerStopRequestedError
        if self._cancelled:
            raise WorkerCancelledError
        now = self._clock()
        if not force and now - self._last_check < self._minimum_poll_interval:
            return
        self._last_check = now
        try:
            task = self._connector.get_task(self._task_id)
        except CloudConnectorError:
            raise
        status = task.get("status") if isinstance(task, Mapping) else None
        if status in {"cancel_requested", "cancelled"}:
            self._cancelled = True
            raise WorkerCancelledError
        if status != "running":
            raise WorkerProtocolError("Cloud task lease is no longer running.")


TaskHandler = Callable[[CloudTaskEnvelope, CancellationToken], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class WorkerCycleResult:
    status: str
    task_id: str | None = None


def _validate_metadata(value: Mapping[str, Any]) -> dict[str, Any]:
    """Copy JSON-only metadata while rejecting local paths and media payloads."""

    def visit(item: Any, depth: int = 0) -> Any:
        if depth > 8:
            raise WorkerProtocolError("Task result nesting is too deep.")
        if isinstance(item, Mapping):
            clean: dict[str, Any] = {}
            for key, child in item.items():
                if not isinstance(key, str):
                    raise WorkerProtocolError("Task result keys must be strings.")
                snake_key = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", key)
                snake_key = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", snake_key)
                normalized = re.sub(r"[^a-z0-9]+", "_", snake_key.lower()).strip("_")
                sensitive_names = {
                    "token", "password", "secret", "credential", "authorization",
                    "bearer", "api_key", "private_key",
                }
                sensitive_suffixes = (
                    "_token", "_password", "_secret", "_credential",
                    "_authorization", "_bearer", "_api_key", "_private_key",
                )
                sensitive_prefixes = (
                    "password_", "secret_", "credential_", "authorization_",
                    "bearer_", "api_key_", "private_key_",
                )
                sensitive_key = (
                    normalized in sensitive_names
                    or normalized.endswith(sensitive_suffixes)
                    or normalized.startswith(sensitive_prefixes)
                    or (normalized.startswith("token_") and normalized != "token_count")
                )
                if (
                    normalized in _FORBIDDEN_KEYS
                    or normalized.endswith(("_path", "_filename", "_file_name", "_uri"))
                    or sensitive_key
                ):
                    raise WorkerProtocolError(
                        "Sensitive or local file fields are not allowed in Cloud results."
                    )
                clean[key[:128]] = visit(child, depth + 1)
            return clean
        if isinstance(item, (list, tuple)):
            if len(item) > 1000:
                raise WorkerProtocolError("Task result list is too large.")
            return [visit(child, depth + 1) for child in item]
        if isinstance(item, str):
            if _LOCAL_PATH.search(item.strip()) or _FILE_URI.search(item):
                raise WorkerProtocolError("Local paths are not allowed in Cloud results.")
            if len(item) > 16_384:
                raise WorkerProtocolError("Task result text is too long.")
            return item
        if item is None or isinstance(item, (bool, int, float)):
            return item
        raise WorkerProtocolError("Task results must contain JSON metadata only.")

    if not isinstance(value, Mapping):
        raise WorkerProtocolError("Task handler must return a metadata object.")
    result = visit(value)
    try:
        encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise WorkerProtocolError("Task result is not valid JSON metadata.") from exc
    if len(encoded.encode("utf-8")) > 64 * 1024:
        raise WorkerProtocolError("Task result exceeds the 64 KB limit.")
    return result


class DesktopCloudWorker:
    """One-task-at-a-time Cloud worker; dormant until explicitly run by a caller."""

    def __init__(
        self,
        connector: WorkerConnector,
        device_id: str,
        handlers: Mapping[str, TaskHandler],
        *,
        poll_interval: float = 10.0,
        max_backoff: float = 120.0,
        supported_profiles: list[str] | None = None,
        stop_event: threading.Event | None = None,
        wait: Callable[[float], bool] | None = None,
        authorization_check: Callable[[], bool] | None = None,
        authorization_interval: float = 60.0,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", device_id):
            raise ValueError("Invalid device identifier.")
        if not 1.0 <= poll_interval <= 300.0:
            raise ValueError("poll_interval must be between 1 and 300 seconds.")
        if not poll_interval <= max_backoff <= 900.0:
            raise ValueError("max_backoff must be between poll_interval and 900 seconds.")
        if not 1.0 <= authorization_interval <= 3600.0:
            raise ValueError("authorization_interval must be between 1 and 3600 seconds.")
        unknown = set(handlers) - SUPPORTED_TASK_TYPES
        if unknown:
            raise ValueError("Handler registry contains unsupported task types.")
        if handlers and not supported_profiles:
            raise ValueError("A non-empty supported profile allowlist is required.")
        if supported_profiles is not None and (
            not 1 <= len(supported_profiles) <= 8
            or any(
                not isinstance(item, str) or not _PROFILE.fullmatch(item)
                for item in supported_profiles
            )
            or len(supported_profiles) != len(set(supported_profiles))
        ):
            raise ValueError("Invalid supported profile allowlist.")
        self._connector = connector
        self._device_id = device_id
        self._handlers = dict(handlers)
        self._supported_profiles = (
            tuple(sorted(supported_profiles)) if supported_profiles is not None else None
        )
        self._poll_interval = poll_interval
        self._max_backoff = max_backoff
        self._stop_event = stop_event or threading.Event()
        self._wait = wait or self._stop_event.wait
        self._authorization_check = authorization_check
        self._authorization_interval = authorization_interval
        self._last_authorization_check: float | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._handlers)

    def stop(self) -> None:
        self._stop_event.set()

    def run_once(self) -> WorkerCycleResult:
        """Claim and process at most one task; never sleeps or starts a thread."""
        if self._stop_event.is_set():
            return WorkerCycleResult("stopped")
        if not self._handlers:
            return WorkerCycleResult("disabled")

        if self._authorization_check is not None:
            now = time.monotonic()
            due = (
                self._last_authorization_check is None
                or now - self._last_authorization_check >= self._authorization_interval
            )
            if due:
                self._last_authorization_check = now
                try:
                    authorized = self._authorization_check() is True
                except Exception:
                    authorized = False
                if not authorized:
                    # Stop before claiming another task when either Cloud or local
                    # device entitlement has expired or can no longer be verified.
                    self._stop_event.set()
                    return WorkerCycleResult("stopped")

        supported = sorted(self._handlers)
        try:
            response = self._connector.claim_task(
                self._device_id,
                supported,
                list(self._supported_profiles) if self._supported_profiles is not None else None,
            )
        except CloudConnectorError:
            return WorkerCycleResult("retry")
        task = response.get("task") if isinstance(response, Mapping) else None
        if task is None:
            return WorkerCycleResult("idle")
        if not isinstance(task, Mapping):
            return WorkerCycleResult("rejected")

        task_id = task.get("id")
        if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
            return WorkerCycleResult("rejected")
        try:
            envelope = self._parse_task(task)
        except WorkerProtocolError:
            self._safe_fail(task_id, "Cloud task metadata is invalid.")
            return WorkerCycleResult("rejected", task_id)

        handler = self._handlers.get(envelope.task_type)
        if handler is None:
            self._safe_fail(task_id, "This desktop does not support the task type.")
            return WorkerCycleResult("rejected", task_id)

        token = CancellationToken(
            self._connector, task_id, stop_event=self._stop_event
        )
        try:
            token.raise_if_cancelled(force=True)
            result = _validate_metadata(handler(envelope, token))
            token.raise_if_cancelled(force=True)
        except WorkerStopRequestedError:
            # Local shutdown is not a user cancellation; leave lease recovery to Cloud.
            return WorkerCycleResult("stopped", task_id)
        except WorkerCancelledError:
            self._safe_fail(task_id, "Task cancelled by user.")
            return WorkerCycleResult("cancelled", task_id)
        except CloudConnectorError:
            # The lease may still be active. Do not report success or failure;
            # let the API expire/recover the lease if connectivity stays down.
            return WorkerCycleResult("retry", task_id)
        except Exception:
            # Never forward exception text: it may contain local paths or secrets.
            self._safe_fail(task_id, "Task handler failed.")
            return WorkerCycleResult("failed", task_id)

        try:
            completion = self._connector.complete_task(task_id, self._device_id, result)
        except CloudConnectorError:
            return WorkerCycleResult("retry", task_id)
        if completion.get("completed") is False:
            return WorkerCycleResult("cancelled", task_id)
        return WorkerCycleResult("completed", task_id)

    def run_forever(self) -> None:
        """Poll with bounded exponential backoff until stop() is requested."""
        delay = self._poll_interval
        while not self._stop_event.is_set():
            try:
                outcome = self.run_once()
            except Exception:
                # Keep the worker alive after unexpected cycle failures without
                # exposing exception text that may contain local paths or secrets.
                outcome = WorkerCycleResult("retry")
            if outcome.status == "stopped":
                break
            if outcome.status == "retry":
                self._wait(delay)
                delay = min(delay * 2, self._max_backoff)
            else:
                delay = self._poll_interval
                self._wait(self._poll_interval)

    def _safe_fail(self, task_id: str, message: str) -> None:
        try:
            self._connector.fail_task(task_id, self._device_id, message)
        except CloudConnectorError:
            # Lease recovery is server-owned; never retry a stale failure blindly.
            return

    @staticmethod
    def _parse_task(task: Mapping[str, Any]) -> CloudTaskEnvelope:
        task_id = task.get("id")
        task_type = task.get("task_type")
        profile = task.get("profile")
        prompt = task.get("prompt", "")
        options = task.get("options", {})
        status = task.get("status")
        if (
            not isinstance(task_id, str)
            or not _TASK_ID.fullmatch(task_id)
            or not isinstance(task_type, str)
            or task_type not in SUPPORTED_TASK_TYPES
            or not isinstance(profile, str)
            or not _PROFILE.fullmatch(profile)
            or not isinstance(prompt, str)
            or len(prompt) > 4000
            or not isinstance(options, Mapping)
            or status != "running"
        ):
            raise WorkerProtocolError("Cloud task envelope is invalid.")
        # Apply metadata restrictions to prompts and options before exposing them to handlers.
        _validate_metadata({"prompt": prompt})
        clean_options = _validate_metadata(options)
        return CloudTaskEnvelope(task_id, task_type, profile, prompt, clean_options)
