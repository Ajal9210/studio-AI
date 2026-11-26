"""Fail-closed lifecycle control for the optional desktop Cloud task worker."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Literal, Protocol


class _Worker(Protocol):
    @property
    def enabled(self) -> bool: ...

    def run_forever(self) -> None: ...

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
