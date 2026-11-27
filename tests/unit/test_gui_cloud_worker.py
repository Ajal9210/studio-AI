from __future__ import annotations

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
        def start(self) -> str:
            current = threading.current_thread()
            observed.append((current.name, current.daemon))
            started.set()
            return "started"

    window = object.__new__(gui.WeddingEditorWindow)
    window.cloud_worker_lifecycle = Lifecycle()
    caller_thread = threading.get_ident()

    window._resume_cloud_worker()

    assert started.wait(1.0)
    assert observed == [("studio-cloud-worker-resume", True)]
    assert threading.get_ident() == caller_thread
