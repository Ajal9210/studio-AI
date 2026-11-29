"""Fail-closed lifecycle control for the optional desktop Cloud task worker."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal, Protocol


class _Worker(Protocol):
    @property
    def enabled(self) -> bool: ...

    def run_forever(self) -> None: ...

    def stop(self) -> None: ...


WorkerStartResult = Literal[
    "started",
    "already_running",
    "not_entitled",
    "not_configured",
    "no_handlers",
    "start_failed",
    "stop_failed",
    "session_update_failed",
]


class CloudWorkerLifecycle:
    """Start one worker only after entitlement and handler checks; stop before logout."""

    def __init__(
        self,
        worker_factory: Callable[[], _Worker | None],
        entitlement_check: Callable[[], bool],
        *,
        join_timeout_seconds: float = 5.0,
    ) -> None:
        if not 0.0 <= join_timeout_seconds <= 60.0:
            raise ValueError("join_timeout_seconds must be between 0 and 60 seconds.")
        self._worker_factory = worker_factory
        self._entitlement_check = entitlement_check
        self._join_timeout_seconds = join_timeout_seconds
        # Serialize start/stop/restart so an old-session worker cannot race a replacement.
        self._operation_lock = threading.RLock()
        self._lock = threading.RLock()
        self._worker: _Worker | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    @contextmanager
    def account_operation(self) -> Iterator[None]:
        """Serialize a complete Cloud login/logout transaction with worker lifecycle calls."""
        with self._operation_lock:
            yield

    def start(self) -> WorkerStartResult:
        """Start at most one daemon thread; any missing authorization fails closed."""
        with self._operation_lock:
            with self._lock:
                if self._thread is not None and self._thread.is_alive():
                    return "already_running"
                self._worker = None
                self._thread = None

                try:
                    worker = self._worker_factory()
                except Exception:
                    return "not_configured"
                if worker is None:
                    return "not_configured"
                try:
                    if not worker.enabled:
                        return "no_handlers"
                except Exception:
                    return "not_configured"

                try:
                    if self._entitlement_check() is not True:
                        return "not_entitled"
                except Exception:
                    return "not_entitled"

                thread = threading.Thread(
                    target=self._run_worker,
                    args=(worker,),
                    name="studio-cloud-task-worker",
                    daemon=True,
                )
                self._worker = worker
                self._thread = thread
                try:
                    thread.start()
                except RuntimeError:
                    self._worker = None
                    self._thread = None
                    return "start_failed"
                return "started"

    def stop(self, *, timeout_seconds: float | None = None) -> bool:
        """Request cooperative stop and wait; False means logout/close must be blocked."""
        with self._operation_lock:
            timeout = (
                self._join_timeout_seconds if timeout_seconds is None else timeout_seconds
            )
            if not 0.0 <= timeout <= 60.0:
                raise ValueError("timeout_seconds must be between 0 and 60 seconds.")

            with self._lock:
                worker = self._worker
                thread = self._thread
                if worker is None or thread is None:
                    self._worker = None
                    self._thread = None
                    return True
                try:
                    worker.stop()
                except Exception:
                    return False

            if thread is not threading.current_thread():
                thread.join(timeout)
            stopped = not thread.is_alive()
            if stopped:
                with self._lock:
                    if self._thread is thread:
                        self._worker = None
                        self._thread = None
            return stopped

    def restart(
        self,
        *,
        before_start: Callable[[], None] | None = None,
        timeout_seconds: float | None = None,
    ) -> WorkerStartResult:
        """Stop the old worker, persist a validated session, then start its replacement."""
        with self._operation_lock:
            if not self.stop(timeout_seconds=timeout_seconds):
                return "stop_failed"
            if before_start is not None:
                try:
                    before_start()
                except Exception:
                    # Do not expose persistence errors; they may contain local paths or secrets.
                    return "session_update_failed"
            return self.start()

    def _run_worker(self, worker: _Worker) -> None:
        try:
            worker.run_forever()
        except Exception:
            # Do not log arbitrary handler exceptions: they may contain local paths or secrets.
            return
        finally:
            with self._lock:
                if self._worker is worker:
                    self._worker = None
                    self._thread = None
