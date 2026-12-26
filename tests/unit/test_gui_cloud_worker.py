from __future__ import annotations

from contextlib import nullcontext

from wedding_editor import gui


class _SessionStore:
    def load_settings(self) -> dict[str, str]:
        return {
            "base_url": "https://cloud.example",
            "device_id": "desktop-worker-0001",
        }

    def load_token(self) -> str:
        return "test-token"

    def load_session(self) -> tuple[dict[str, str], str]:
        return self.load_settings(), self.load_token()


class _IdleConnector:
    def __init__(self) -> None:
        self.claim: tuple[str, list[str] | None, list[str] | None] | None = None

    def claim_task(
        self,
        device_id,
        supported_task_types=None,
        supported_profiles=None,
    ):
        self.claim = (device_id, supported_task_types, supported_profiles)
        return {"task": None}


def test_gui_worker_factory_registers_only_supported_wedding_tasks(monkeypatch) -> None:
    connector = _IdleConnector()
    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_session_store = _SessionStore()
    window._cloud_worker_license_active = lambda: True
    monkeypatch.setattr(gui, "CloudConnector", lambda _config: connector)

    worker = window._build_cloud_worker()

    assert worker is not None
    assert worker.enabled is True
    assert worker.run_once().status == "idle"
    assert connector.claim == (
        "desktop-worker-0001",
        ["creative_plan"],
        ["wedding_cinematic"],
    )



def test_gui_resumes_saved_cloud_worker_on_a_background_thread() -> None:
    import threading

    started = threading.Event()
    observed: list[tuple[str, bool]] = []

    class Lifecycle:
        def account_operation(self):
            return nullcontext()

        def start(self) -> str:
            current = threading.current_thread()
            observed.append((current.name, current.daemon))
            started.set()
            return "started"

    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_worker_lifecycle = Lifecycle()
    window._cloud_worker_resume_cancelled = threading.Event()
    caller_thread = threading.get_ident()

    window._resume_cloud_worker()

    assert started.wait(1.0)
    assert observed == [("studio-cloud-worker-resume", True)]
    assert threading.get_ident() == caller_thread



def test_gui_shutdown_cancels_a_cloud_worker_resume_that_has_not_started() -> None:
    import threading
    from contextlib import contextmanager

    entered = threading.Event()
    finished = threading.Event()
    starts: list[bool] = []

    class Lifecycle:
        @contextmanager
        def account_operation(self):
            entered.set()
            try:
                yield
            finally:
                finished.set()

        def start(self) -> str:
            starts.append(True)
            return "started"

    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_worker_lifecycle = Lifecycle()
    window._cloud_worker_resume_cancelled = threading.Event()
    window._cloud_worker_resume_cancelled.set()

    window._resume_cloud_worker()

    assert entered.wait(1.0)
    assert finished.wait(1.0)
    assert starts == []


def test_diagnostic_flush_requires_the_exact_saved_session_and_consent() -> None:
    cases = [
        (
            {"base_url": "https://cloud.example", "diagnostics_upload_consent": True},
            "test-token",
            True,
        ),
        (
            {"base_url": "https://cloud.example", "diagnostics_upload_consent": False},
            "test-token",
            False,
        ),
        (
            {"base_url": "https://cloud.example", "diagnostics_upload_consent": True},
            "stale-token",
            False,
        ),
        (
            {"base_url": "https://other-cloud.example", "diagnostics_upload_consent": True},
            "test-token",
            False,
        ),
    ]

    for settings, saved_token, expected in cases:
        class SessionStore:
            def load_session(self):
                return settings, saved_token

        window = object.__new__(gui.WeddingEditorWindow)
        window.cloud_session_store = SessionStore()
        window.cloud_worker_lifecycle = gui.CloudWorkerLifecycle(lambda: None, lambda: False)
        flushed: list[tuple[str, str]] = []
        window._flush_diagnostic_queue = (
            lambda base_url, token: flushed.append((base_url, token))
        )

        result = window._flush_diagnostic_queue_for_saved_session(
            "https://cloud.example", "test-token"
        )

        assert result is expected
        assert flushed == (
            [("https://cloud.example", "test-token")] if expected else []
        )
