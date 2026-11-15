"""Process-local rate limiting for sensitive Cloud API endpoints.

The limiter has no third-party dependency: it keeps a sliding window of
timestamps per (scope, client, identity) key. Identities such as email
addresses are hashed before they become part of a key, so raw addresses never
reach this module's state.

Deployment note: state lives inside one Python process. A deployment with
several workers or replicas needs a shared limiter (for example Redis) behind
the same interface, otherwise each worker enforces its own budget.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request, status

from app.core.config import get_settings


@dataclass(frozen=True)
class Limit:
    """Budget for one scope: at most ``max_events`` per ``window_seconds``."""

    max_events: int
    window_seconds: int


# Five failed password checks per quarter hour, per client address and account.
LOGIN_FAILURES = Limit(max_events=5, window_seconds=15 * 60)
DESKTOP_LOGIN_FAILURES = Limit(max_events=5, window_seconds=15 * 60)
# Contract: apply rate limits to device registration, heartbeat and task creation.
DEVICE_REGISTRATION = Limit(max_events=60, window_seconds=60)
DEVICE_HEARTBEAT = Limit(max_events=240, window_seconds=60)
TASK_CREATION = Limit(max_events=60, window_seconds=60)

_RETRY_MESSAGE = "Too many requests. Try again later."


class _SlidingWindowStore:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def state(self, key: str, window_seconds: int, now: float) -> tuple[int, float]:
        """Return the number of live events and the seconds until the oldest expires."""
        with self._lock:
            events = self._events.get(key)
            if events is None:
                return 0, 0.0
            threshold = now - window_seconds
            while events and events[0] <= threshold:
                events.popleft()
            if not events:
                self._events.pop(key, None)
                return 0, 0.0
            return len(events), max(0.0, events[0] + window_seconds - now)

    def record(self, key: str, window_seconds: int, now: float) -> None:
        with self._lock:
            events = self._events.setdefault(key, deque())
            events.append(now)
            threshold = now - window_seconds
            while events and events[0] <= threshold:
                events.popleft()

    def clear(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


_store = _SlidingWindowStore()


def _enabled() -> bool:
    return get_settings().rate_limit_enabled


def _client_address(request: Request) -> str:
    client = request.client
    return client.host if client is not None and client.host else "unknown"


def _identity_digest(identity: str | None) -> str:
    if not identity:
        return "-"
    return hashlib.sha256(identity.strip().lower().encode("utf-8")).hexdigest()[:16]


def _key(scope: str, request: Request, identity: str | None) -> str:
    return f"{scope}|{_client_address(request)}|{_identity_digest(identity)}"


def _reject(retry_after: float) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=_RETRY_MESSAGE,
        headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
    )


def check(scope: str, limit: Limit, request: Request, identity: str | None = None) -> None:
    """Reject the request when the budget is already used up, without consuming it."""
    if not _enabled():
        return
    count, retry_after = _store.state(
        _key(scope, request, identity), limit.window_seconds, time.monotonic()
    )
    if count >= limit.max_events:
        raise _reject(retry_after)


def record(scope: str, limit: Limit, request: Request, identity: str | None = None) -> None:
    """Count one event against the budget."""
    if not _enabled():
        return
    _store.record(_key(scope, request, identity), limit.window_seconds, time.monotonic())


def clear(scope: str, request: Request, identity: str | None = None) -> None:
    """Forget recorded events, for example after a successful login."""
    if not _enabled():
        return
    _store.clear(_key(scope, request, identity))


def enforce(scope: str, limit: Limit, request: Request, identity: str | None = None) -> None:
    """Check the budget and count the current request in one step."""
    check(scope, limit, request, identity)
    record(scope, limit, request, identity)


def limiter(scope: str, limit: Limit) -> Callable[[Request], None]:
    """Build a FastAPI dependency that applies ``limit`` to a route."""

    def dependency(request: Request) -> None:
        enforce(scope, limit, request)

    return dependency


def reset() -> None:
    """Drop all recorded events. Intended for tests."""
    _store.reset()
