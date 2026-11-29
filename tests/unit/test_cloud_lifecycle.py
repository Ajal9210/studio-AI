from __future__ import annotations

import threading

import pytest

from wedding_editor.cloud.lifecycle import CloudWorkerLifecycle


class FakeWorker:
    def __init__(self, *, enabled: bool = True, stoppable: bool = True) -> None:
        self.enabled = enabled
        self.stoppable = stoppable
        self.started = threading.Event()
        self.release = threading.Event()

    def run_forever(self) -> None:
        self.started.set()
        self.release.wait()

    def stop(self) -> None:
        if self.stoppable:
            self.release.set()


def test_start_fails_closed_when_license_is_inactive() -> None:
    factory_calls: list[bool] = []
    lifecycle = CloudWorkerLifecycle(
        lambda: factory_calls.append(True) or FakeWorker(),
        lambda: False,
    )

    assert lifecycle.start() == "not_entitled"
    assert factory_calls == [True]
    assert lifecycle.running is False


def test_entitlement_exception_fails_closed() -> None:
    def broken_check() -> bool:
        raise RuntimeError("sensitive diagnostic text")

    lifecycle = CloudWorkerLifecycle(lambda: FakeWorker(), broken_check)

    assert lifecycle.start() == "not_entitled"
    assert lifecycle.running is False


def test_empty_handler_registry_never_starts_or_checks_entitlement() -> None:
    worker = FakeWorker(enabled=False)

    def unexpected_entitlement_check() -> bool:
        raise AssertionError("license check must wait until a handler is registered")

    lifecycle = CloudWorkerLifecycle(lambda: worker, unexpected_entitlement_check)

    assert lifecycle.start() == "no_handlers"
    assert worker.started.is_set() is False
    assert lifecycle.running is False


def test_missing_session_configuration_does_not_start() -> None:
    lifecycle = CloudWorkerLifecycle(lambda: None, lambda: True)

    assert lifecycle.start() == "not_configured"
    assert lifecycle.running is False


def test_worker_starts_once_and_stops_before_session_teardown() -> None:
    worker = FakeWorker()
    lifecycle = CloudWorkerLifecycle(lambda: worker, lambda: True)

    assert lifecycle.start() == "started"
    assert worker.started.wait(1.0)
    assert lifecycle.running is True
    assert lifecycle.start() == "already_running"
    assert lifecycle.stop(timeout_seconds=1.0) is True
    assert lifecycle.running is False


def test_unresponsive_worker_blocks_logout_until_it_exits() -> None:
    worker = FakeWorker(stoppable=False)
    lifecycle = CloudWorkerLifecycle(lambda: worker, lambda: True)

    assert lifecycle.start() == "started"
    assert worker.started.wait(1.0)
    assert lifecycle.stop(timeout_seconds=0.01) is False
    assert lifecycle.running is True

    worker.release.set()
    assert lifecycle.stop(timeout_seconds=1.0) is True
    assert lifecycle.running is False


def test_factory_exception_is_reported_without_exposing_details() -> None:
    def broken_factory() -> FakeWorker:
        raise RuntimeError("C:/Users/private/token.txt")

    lifecycle = CloudWorkerLifecycle(broken_factory, lambda: True)

    assert lifecycle.start() == "not_configured"
    assert lifecycle.running is False


def test_invalid_join_timeout_is_rejected() -> None:
    with pytest.raises(ValueError):
        CloudWorkerLifecycle(lambda: None, lambda: True, join_timeout_seconds=61.0)


def test_restart_stops_old_worker_before_persisting_and_starting_replacement() -> None:
    old_worker = FakeWorker()
    new_worker = FakeWorker()
    workers = iter((old_worker, new_worker))
    events: list[str] = []

    def factory() -> FakeWorker:
        events.append("factory")
        return next(workers)

    lifecycle = CloudWorkerLifecycle(factory, lambda: True)

    assert lifecycle.start() == "started"
    assert old_worker.started.wait(1.0)
    assert lifecycle.restart(before_start=lambda: events.append("persist")) == "started"
    assert old_worker.release.is_set()
    assert new_worker.started.wait(1.0)
    assert events == ["factory", "persist", "factory"]

    assert lifecycle.stop(timeout_seconds=1.0) is True


def test_restart_does_not_replace_worker_when_old_worker_cannot_stop() -> None:
    old_worker = FakeWorker(stoppable=False)
    factory_calls: list[bool] = []
    persisted: list[bool] = []
    lifecycle = CloudWorkerLifecycle(
        lambda: factory_calls.append(True) or old_worker,
        lambda: True,
    )

    assert lifecycle.start() == "started"
    assert old_worker.started.wait(1.0)
    assert lifecycle.restart(
        before_start=lambda: persisted.append(True),
        timeout_seconds=0.01,
    ) == "stop_failed"
    assert lifecycle.running is True
    assert factory_calls == [True]
    assert persisted == []

    old_worker.release.set()
    assert lifecycle.stop(timeout_seconds=1.0) is True


def test_restart_does_not_start_worker_when_session_persistence_fails() -> None:
    old_worker = FakeWorker()
    factory_calls: list[bool] = []
    lifecycle = CloudWorkerLifecycle(
        lambda: factory_calls.append(True) or old_worker,
        lambda: True,
    )

    assert lifecycle.start() == "started"
    assert old_worker.started.wait(1.0)

    def fail_persist() -> None:
        raise RuntimeError("private local path must not escape")

    assert lifecycle.restart(before_start=fail_persist) == "session_update_failed"
    assert old_worker.release.is_set()
    assert lifecycle.running is False
    assert factory_calls == [True]



def test_account_operations_serialize_login_and_logout_transitions() -> None:
    lifecycle = CloudWorkerLifecycle(lambda: None, lambda: False)
    login_entered = threading.Event()
    release_login = threading.Event()
    logout_attempting = threading.Event()
    logout_entered = threading.Event()

    def login_transition() -> None:
        with lifecycle.account_operation():
            login_entered.set()
            assert release_login.wait(1.0)

    def logout_transition() -> None:
        assert login_entered.wait(1.0)
        logout_attempting.set()
        with lifecycle.account_operation():
            logout_entered.set()

    login_thread = threading.Thread(target=login_transition)
    logout_thread = threading.Thread(target=logout_transition)
    login_thread.start()
    logout_thread.start()

    assert login_entered.wait(1.0)
    assert logout_attempting.wait(1.0)
    assert not logout_entered.wait(0.05)

    release_login.set()
    login_thread.join(1.0)
    logout_thread.join(1.0)

    assert not login_thread.is_alive()
    assert not logout_thread.is_alive()
    assert logout_entered.is_set()
