"""Real Tk widget tests for :class:`wedding_editor.gui.WeddingEditorWindow`.

Bu testlar oynani ``withdraw()`` qilingan ildiz ustida quradi (displey talab
qilinmaydi, lekin Windows'da real Tk ishlaydi) va foydalanuvchi o'rniga
dialog/thread/polling chegaralarini boshqaradi. Manba kod o'zgarmaydi.
"""

from __future__ import annotations

import contextlib
import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace

import pytest

import wedding_editor.gui as gui
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import ConfigError
from wedding_editor.core.policy import PathRole, build_policy
from wedding_editor.gui import PROJECT_SCHEMA, WeddingEditorWindow

MEDIA_INDEX_SCHEMA = "wedding-media-index/1"


# --- helpers ---------------------------------------------------------------


class FakeDialogs:
    """``messagebox``/``filedialog`` o'rnini bosuvchi yozib oluvchi."""

    def __init__(self, *, answer: bool = True, path: str = "") -> None:
        self.answer = answer
        self.path = path
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def showinfo(self, *args: object, **_kwargs: object) -> None:
        self.calls.append(("info", args))

    def showerror(self, *args: object, **_kwargs: object) -> None:
        self.calls.append(("error", args))

    def showwarning(self, *args: object, **_kwargs: object) -> None:
        self.calls.append(("warning", args))

    def askyesno(self, *args: object, **_kwargs: object) -> bool:
        self.calls.append(("askyesno", args))
        return self.answer

    def askopenfilename(self, *args: object, **_kwargs: object) -> str:
        self.calls.append(("openfilename", args))
        return self.path

    def askdirectory(self, *args: object, **_kwargs: object) -> str:
        self.calls.append(("askdirectory", args))
        return self.path

    @property
    def last(self) -> tuple[str, tuple[object, ...]]:
        return self.calls[-1]


def _walk(widget: tk.Misc) -> list[tk.Misc]:
    found: list[tk.Misc] = []
    for child in widget.winfo_children():
        found.append(child)
        found.extend(_walk(child))
    return found


def _find(widget: tk.Misc, kind: type, *, text: str | None = None) -> tk.Misc:
    for child in _walk(widget):
        if isinstance(child, kind) and (text is None or str(child.cget("text")) == text):
            return child
    raise AssertionError(f"{kind.__name__} topilmadi: {text!r}")


def _dialogs_on(window: WeddingEditorWindow) -> FakeDialogs:
    dialogs = window.__dict__["_test_dialogs"]
    assert isinstance(dialogs, FakeDialogs)
    return dialogs


@pytest.fixture
def tk_root() -> tk.Tk:
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk/Tcl GUI runtime is unavailable on this CI runner: {exc}")
    root.withdraw()
    yield root
    with contextlib.suppress(tk.TclError):
        root.destroy()


@pytest.fixture
def config(tmp_path: Path) -> AppConfig:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    (source / "original.mp4").write_bytes(b"original-media-placeholder")
    return AppConfig(project_root=tmp_path, source_roots=(source,), output_root=output)


@pytest.fixture
def window(
    tk_root: tk.Tk, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> WeddingEditorWindow:
    dialogs = FakeDialogs()
    monkeypatch.setattr(gui, "messagebox", dialogs)
    monkeypatch.setattr(gui, "filedialog", dialogs)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    app = WeddingEditorWindow(tk_root, config, policy)
    app.__dict__["_test_dialogs"] = dialogs
    return app


def _write_index(output: Path, source: Path, files: list[dict[str, object]]) -> Path:
    path = output / "media_index.json"
    path.write_text(
        json.dumps({"schema": MEDIA_INDEX_SCHEMA, "source_root": str(source), "files": files}),
        encoding="utf-8",
    )
    return path


def _activate_test_project(window: WeddingEditorWindow, config: AppConfig) -> None:
    assert config.output_root is not None
    folder = config.output_root / "project-20260101-000000-media-test"
    folder.mkdir(exist_ok=True)
    window.active_project_path = folder
    window.active_project_payload = {"project_id": folder.name, "title": "Test project"}


def _video_record(identifier: str = "m1") -> dict[str, object]:
    return {
        "id": identifier,
        "relative_path": "original.mp4",
        "extension": ".mp4",
        "duration_seconds": 12.5,
        "size_bytes": 24,
    }


# --- window construction ---------------------------------------------------


def test_window_builds_core_widgets(window: WeddingEditorWindow) -> None:
    assert isinstance(window.tree, ttk.Treeview)
    assert isinstance(window.video_combo, ttk.Combobox)
    assert isinstance(window.diag, tk.Text)
    assert str(window.render_button.cget("state")) != "disabled"
    assert str(window.send_premiere_button.cget("state")) == "disabled"
    assert str(window.diag.cget("state")) == "disabled"


def test_refresh_projects_lists_only_valid_metadata(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    good = config.output_root / "project-20260101-000000-good"
    good.mkdir()
    (good / "project.json").write_text(
        json.dumps(
            {
                "schema": PROJECT_SCHEMA,
                "project_id": good.name,
                "title": "Yaxshi loyiha",
                "created_at": "2026-01-01T00:00:00+00:00",
                "status": "new",
            }
        ),
        encoding="utf-8",
    )
    broken = config.output_root / "project-20260101-000001-broken"
    broken.mkdir()
    (broken / "project.json").write_text("{not json", encoding="utf-8")

    window.refresh_projects()

    assert list(window.projects) == [good.name]
    assert window.tree.get_children() == (good.name,)
    assert window.tree.item(good.name, "values")[1] == "new"


# --- create dialog ---------------------------------------------------------


def test_create_dialog_rejects_blank_title(window: WeddingEditorWindow) -> None:
    window.create_dialog()
    dialog = _find(window.root, tk.Toplevel)
    _find(dialog, ttk.Button, text="Yaratish").invoke()

    assert window.projects == {}
    assert _dialogs_on(window).last[0] == "error"
    assert "Loyiha yaratilmadi" in str(_dialogs_on(window).last[1][0])


def test_create_dialog_rejects_unknown_profile(window: WeddingEditorWindow) -> None:
    window.create_dialog()
    dialog = _find(window.root, tk.Toplevel)
    _find(dialog, ttk.Combobox).set("Mavjud bo'lmagan profil")
    _find(dialog, ttk.Button, text="Yaratish").invoke()

    assert window.projects == {}
    assert _dialogs_on(window).last[0] == "error"
    assert str(_dialogs_on(window).last[1][0]) == "Profil tanlanmagan"


def test_create_dialog_creates_project_and_selects_it(window: WeddingEditorWindow) -> None:
    window.create_dialog()
    dialog = _find(window.root, tk.Toplevel)
    _find(dialog, ttk.Entry).insert(0, "Ali va Vali to'yi")
    _find(dialog, ttk.Button, text="Yaratish").invoke()

    assert len(window.projects) == 1
    project_id = next(iter(window.projects))
    assert window.tree.selection() == (project_id,)
    assert "Ali va Vali to'yi" in str(window.active.cget("text"))
    assert window.active_profile_id == window.profile_catalog.default_profile
    assert _dialogs_on(window).last[0] == "info"


# --- open project ----------------------------------------------------------


def test_open_project_requires_selection(window: WeddingEditorWindow) -> None:
    window.open_project()

    assert _dialogs_on(window).last[0] == "warning"


def test_open_project_reads_metadata(window: WeddingEditorWindow, config: AppConfig) -> None:
    assert config.output_root is not None
    folder = config.output_root / "project-20260101-000000-open"
    folder.mkdir()
    (folder / "project.json").write_text(
        json.dumps(
            {
                "schema": PROJECT_SCHEMA,
                "project_id": folder.name,
                "title": "Ochiladigan loyiha",
                "profile_id": "event_documentary",
                "project_type": "event",
            }
        ),
        encoding="utf-8",
    )
    window.refresh_projects()
    window.tree.selection_set(folder.name)

    window.open_project()

    assert window.active_profile_id == "event_documentary"
    assert "Ochiladigan loyiha" in str(window.active.cget("text"))
    assert _dialogs_on(window).last[0] == "info"


def test_open_project_reports_unknown_profile(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    folder = config.output_root / "project-20260101-000000-ghost"
    folder.mkdir()
    (folder / "project.json").write_text("{}", encoding="utf-8")
    payload = {"project_id": folder.name, "title": "Ghost", "profile_id": "nope"}
    window.projects[folder.name] = (folder, payload)
    window.tree.insert("", "end", iid=folder.name, text="Ghost")
    window.tree.selection_set(folder.name)

    window.open_project()

    assert _dialogs_on(window).last[0] == "error"
    assert str(_dialogs_on(window).last[1][0]) == "Loyiha profili topilmadi"


# --- media index -----------------------------------------------------------


def test_select_media_index_returns_when_cancelled(window: WeddingEditorWindow) -> None:
    _activate_test_project(window, window.config)
    window.select_media_index()

    assert window.media_index_path is None
    assert _dialogs_on(window).last[0] == "askdirectory"


def test_select_media_index_accepts_explicit_user_source_root(
    window: WeddingEditorWindow, config: AppConfig, monkeypatch
) -> None:
    _activate_test_project(window, config)
    outside = config.project_root / "user-selected-originals"
    outside.mkdir()
    _dialogs_on(window).path = str(outside)
    monkeypatch.setattr(window, "start_premiere_bridge", lambda: None)
    monkeypatch.setattr(window, "start_ai_core_montage", lambda: None)

    window.select_media_index()

    assert window.media_index_path is not None
    assert window.media_index_path.is_file()
    assert window.policy.role_of(outside) is PathRole.SOURCE
    assert _dialogs_on(window).last[0] == "info"


def test_select_media_index_summarizes_videos_photos_audio(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    _activate_test_project(window, config)
    source = config.source_roots[0]
    (source / "a.jpg").write_bytes(b"photo")
    (source / "b.wav").write_bytes(b"audio")
    _dialogs_on(window).path = str(source)
    window.start_ai_core_montage = lambda: None  # type: ignore[method-assign]

    window.select_media_index()

    assert window.media_index_path is not None
    assert window.media_index_path.is_file()
    assert len(window.video_choice_by_label) == 1
    assert window.video_combo.cget("values") == tuple(window.video_choice_by_label)
    assert "3 fayl" in str(window.media_status.cget("text"))
    assert _dialogs_on(window).last[0] == "info"


def test_select_media_index_without_videos_sets_hint(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    _activate_test_project(window, config)
    source = config.source_roots[0] / "photos-only"
    source.mkdir()
    (source / "a.jpg").write_bytes(b"photo")
    _dialogs_on(window).path = str(source)

    window.select_media_index()

    assert window.video_choice_by_label == {}
    assert window.video_combo.get() == "Video fayl topilmadi"


# --- single clip render ----------------------------------------------------


def test_render_preview_requires_media_index(window: WeddingEditorWindow) -> None:
    window.render_preview()

    assert "Avval media indeksini tanlang" in str(window.preview_status.cget("text"))


def test_render_preview_requires_selected_clip(window: WeddingEditorWindow, tmp_path: Path) -> None:
    window.media_index_path = tmp_path / "index.json"

    window.render_preview()

    assert "Klip tanlanmagan" in str(window.preview_status.cget("text"))


def test_render_preview_worker_ignores_duplicate_calls(window: WeddingEditorWindow) -> None:
    window.rendering = True

    window.render_preview()

    assert window.rendering is True


def test_render_worker_returns_output(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = tmp_path / "preview.mp4"
    monkeypatch.setattr(gui, "render_single_clip_preview", lambda *_a, **_k: output)
    results: queue.Queue[tuple[bool, Path | Exception]] = queue.Queue()

    WeddingEditorWindow._render_worker(
        tmp_path / "i.json", "m1", window.config, window.policy, results
    )

    assert results.get_nowait() == (True, output)


def test_render_worker_returns_exception(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def boom(*_args: object, **_kwargs: object) -> Path:
        raise RuntimeError("ffmpeg yo'q")

    monkeypatch.setattr(gui, "render_single_clip_preview", boom)
    results: queue.Queue[tuple[bool, Path | Exception]] = queue.Queue()

    WeddingEditorWindow._render_worker(
        tmp_path / "i.json", "m1", window.config, window.policy, results
    )

    succeeded, error = results.get_nowait()
    assert succeeded is False
    assert isinstance(error, RuntimeError)


def test_render_preview_runs_thread_and_polls(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    output = tmp_path / "preview.mp4"
    monkeypatch.setattr(gui, "render_single_clip_preview", lambda *_a, **_k: output)
    window.media_index_path = tmp_path / "index.json"
    window.video_choice_by_label = {"a | 1.00s | m1": {"id": "m1"}}
    window.video_combo.configure(values=tuple(window.video_choice_by_label))
    window.video_combo.set("a | 1.00s | m1")

    window.render_preview()
    assert window.render_thread is not None
    window.render_thread.join(timeout=10)
    window._poll_render_result()

    assert window.rendering is False
    assert window.preview_path == output
    assert "TAYYOR" in str(window.preview_status.cget("text"))


def test_poll_render_result_reports_failure(window: WeddingEditorWindow) -> None:
    window.rendering = True
    window.render_results.put((False, RuntimeError("xato")))

    window._poll_render_result()

    assert window.rendering is False
    assert "Eksport bajarilmadi: xato" in str(window.preview_status.cget("text"))


def test_poll_render_result_reschedules_when_empty(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: list[int] = []
    monkeypatch.setattr(window.root, "after", lambda ms, _fn=None: scheduled.append(int(ms)))

    window._poll_render_result()

    assert scheduled == [100]


# --- auto montage ----------------------------------------------------------



def test_start_ai_core_montage_requires_index(window: WeddingEditorWindow) -> None:
    window.start_ai_core_montage()

    assert "Avval media indeksini tanlang" in str(window.preview_status.cget("text"))
    assert window.auto_running is False


def test_ai_core_worker_stops_at_review_checkpoint(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    assert window.policy.output_root is not None
    plan = SimpleNamespace(
        request=SimpleNamespace(job_id="synthetic-job"),
        policy=window.policy,
    )
    checkpoint = SimpleNamespace(job_state=SimpleNamespace(value="waiting_for_user"))
    monkeypatch.setattr(gui, "build_desktop_pipeline_plan", lambda *_a, **_k: plan)
    monkeypatch.setattr(gui, "run_desktop_pipeline_job", lambda *_a, **_k: checkpoint)
    results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()

    WeddingEditorWindow._ai_core_worker(
        tmp_path / "index.json",
        window.config,
        window.policy,
        "wedding_cinematic",
        results,
        threading.Event(),
    )

    succeeded, report = results.get_nowait()
    assert succeeded is True
    assert isinstance(report, dict)
    assert report["_ai_core_state"] == "waiting_for_user"
    assert report["_ai_core_plan"] is plan
    assert report["_ai_core_checkpoint"] is checkpoint


def test_ai_core_resume_worker_requires_explicit_approval(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = SimpleNamespace(
        request=SimpleNamespace(job_id="synthetic-job"),
        policy=window.policy,
    )
    checkpoint = SimpleNamespace(job_state=SimpleNamespace(value="waiting_for_user"))
    completed = SimpleNamespace(job_state=SimpleNamespace(value="completed"))
    captured: dict[str, object] = {}

    def fake_run(_plan: object, **kwargs: object) -> object:
        captured.update(kwargs)
        approval = kwargs["approval_granted"]
        assert callable(approval)
        assert approval(checkpoint) is True
        assert kwargs["resume_from"] is checkpoint
        return completed

    monkeypatch.setattr(gui, "run_desktop_pipeline_job", fake_run)
    results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()

    WeddingEditorWindow._ai_core_resume_worker(
        plan, checkpoint, results, threading.Event()
    )

    succeeded, report = results.get_nowait()
    assert succeeded is True
    assert isinstance(report, dict)
    assert report["_ai_core_state"] == "completed"


def test_cancel_ai_core_montage_requests_safe_cancellation(
    window: WeddingEditorWindow,
) -> None:
    window.auto_running = True
    window.ai_core_cancel_event = threading.Event()

    window.cancel_ai_core_montage()

    assert window.ai_core_cancel_event.is_set()
    assert "Bekor qilish so'rovi yuborildi" in str(window.preview_status.cget("text"))


def test_start_auto_montage_requires_index(window: WeddingEditorWindow) -> None:
    window.start_auto_montage()

    assert "Avval media indeksini tanlang" in str(window.preview_status.cget("text"))


def test_start_auto_montage_reports_index_error(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    bad = config.output_root / "broken.json"
    bad.write_text("{", encoding="utf-8")
    window.media_index_path = bad

    window.start_auto_montage()

    assert "Indeks xatosi" in str(window.preview_status.cget("text"))


def test_start_auto_montage_requires_video(window: WeddingEditorWindow, config: AppConfig) -> None:
    assert config.output_root is not None
    index = _write_index(
        config.output_root,
        config.source_roots[0],
        [{"id": "p1", "relative_path": "a.jpg", "extension": ".jpg"}],
    )
    window.media_index_path = index

    window.start_auto_montage()

    assert "Indeksda video topilmadi" in str(window.preview_status.cget("text"))


def test_start_auto_montage_respects_user_decline(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    index = _write_index(config.output_root, config.source_roots[0], [_video_record()])
    window.media_index_path = index
    _dialogs_on(window).answer = False

    window.start_auto_montage()

    assert window.auto_running is False
    assert window.auto_thread is None
    assert _dialogs_on(window).last[0] == "askyesno"


def test_auto_worker_returns_report(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(gui, "run_auto_pipeline", lambda *_a, **_k: {"premiere_xml": "x.xml"})
    results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()

    WeddingEditorWindow._auto_worker(
        tmp_path / "i.json", window.config, window.policy, "p", results
    )

    assert results.get_nowait() == (True, {"premiere_xml": "x.xml"})


def test_auto_worker_returns_exception(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise ValueError("tahlil buzildi")

    monkeypatch.setattr(gui, "run_auto_pipeline", boom)
    results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()

    WeddingEditorWindow._auto_worker(
        tmp_path / "i.json", window.config, window.policy, "p", results
    )

    succeeded, error = results.get_nowait()
    assert succeeded is False
    assert isinstance(error, ValueError)


def test_start_auto_montage_completes_and_enables_send(
    window: WeddingEditorWindow, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert config.output_root is not None
    xml = config.output_root / "premiere_import.xml"
    xml.write_text("<xmeml/>", encoding="utf-8")
    index = _write_index(config.output_root, config.source_roots[0], [_video_record()])
    window.media_index_path = index
    monkeypatch.setattr(
        gui,
        "run_auto_pipeline",
        lambda *_a, **_k: {
            "premiere_xml": str(xml),
            "source_files": 3,
            "shots": 12,
            "selected_shots": 8,
            "duration_seconds": 41.5,
            "sync_status": "synthetic",
            "music_included": False,
        },
    )

    window.start_auto_montage()
    assert window.auto_thread is not None
    window.auto_thread.join(timeout=10)
    window._poll_auto_result()

    assert window.auto_running is False
    assert window.auto_xml_path == xml
    assert str(window.send_premiere_button.cget("state")) == "normal"
    status = str(window.preview_status.cget("text"))
    assert "AI TAHLIL TAYYOR" in status
    assert "3 video" in status


def test_poll_auto_result_reports_failure(window: WeddingEditorWindow) -> None:
    window.auto_running = True
    window.auto_results.put((False, RuntimeError("model yo'q")))

    window._poll_auto_result()

    assert window.auto_running is False
    assert "AI montaj tayyorlanmadi: model yo'q" in str(window.preview_status.cget("text"))


def test_poll_auto_result_reschedules_when_empty(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduled: list[int] = []
    monkeypatch.setattr(window.root, "after", lambda ms, _fn=None: scheduled.append(int(ms)))

    window._poll_auto_result()

    assert scheduled == [250]


# --- premiere bridge -------------------------------------------------------


def _allow_test_license(monkeypatch: pytest.MonkeyPatch) -> None:
    class _Decision:
        state = "active"
        can_start_jobs = True

    class _Runtime:
        def status(self) -> _Decision:
            return _Decision()

    class _Credential:
        token = "test-token"

    class _Store:
        def load_or_create(self) -> _Credential:
            return _Credential()

    monkeypatch.setattr(gui, "_create_license_runtime", _Runtime)
    monkeypatch.setattr(gui, "BridgeCredentialStore", _Store)


class FakeBridge:
    def __init__(self, *_args: object, **kwargs: object) -> None:
        self.token = str(kwargs.get("token") or "test-token")
        self.stopped = False

    def start(self) -> tuple[str, int]:
        return ("127.0.0.1", 8123)

    def stop(self) -> None:
        self.stopped = True

    def enqueue_import_xml(self, path: str) -> dict[str, str]:
        return {"id": "abc123", "path": path}

    def preflight_package(self, _path: str) -> dict[str, object]:
        return {
            "receipt_id": "r" * 32,
            "media_count": 2,
            "xml_sha256": "a" * 64,
        }

    def confirm_package_import(self, _receipt_id: str, *, confirmed: bool) -> dict[str, str]:
        assert confirmed is True
        return {"id": "abc123"}


def test_start_premiere_bridge_success(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_test_license(monkeypatch)
    window.active_source_root = None
    monkeypatch.setattr(gui, "PremiereBridge", lambda _root, **kwargs: FakeBridge(**kwargs))
    shown_tokens: list[str] = []
    monkeypatch.setattr(window, "_show_bridge_pairing_token", shown_tokens.append)

    window.start_premiere_bridge()

    assert shown_tokens == ["test-token"]
    assert isinstance(window.premiere_bridge, FakeBridge)
    assert str(window.bridge_button.cget("state")) == "disabled"
    status = str(window.preview_status.cget("text"))
    assert "127.0.0.1:8123" in status
    assert "clipboard" in status.lower()


def test_start_premiere_bridge_is_idempotent(window: WeddingEditorWindow) -> None:
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]

    window.start_premiere_bridge()

    assert "allaqachon ishlayapti" in str(window.preview_status.cget("text"))


def test_start_premiere_bridge_reports_os_error(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_test_license(monkeypatch)

    def boom(_root: object, **_kwargs: object) -> FakeBridge:
        raise OSError("port band")

    monkeypatch.setattr(gui, "PremiereBridge", boom)

    window.start_premiere_bridge()

    assert window.premiere_bridge is None
    assert "Bridge ishga tushmadi: port band" in str(window.preview_status.cget("text"))


def test_send_to_premiere_requires_bridge(window: WeddingEditorWindow) -> None:
    window.send_to_premiere()

    assert "Avval Premiere Bridge'ni yoqing" in str(window.preview_status.cget("text"))


def test_send_to_premiere_requires_xml(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_test_license(monkeypatch)
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]

    window.send_to_premiere()

    assert "Handoff manifest tanlanmadi" in str(window.preview_status.cget("text"))


def test_send_to_premiere_reports_enqueue_error(
    window: WeddingEditorWindow, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_test_license(monkeypatch)
    assert config.output_root is not None
    manifest = config.output_root / "handoff.json"
    manifest.write_text("{}", encoding="utf-8")
    bridge = FakeBridge()

    def boom(_receipt_id: str, *, confirmed: bool) -> dict[str, str]:
        raise ValueError("navbat to'la")

    bridge.confirm_package_import = boom  # type: ignore[method-assign]
    window.premiere_bridge = bridge  # type: ignore[assignment]
    _dialogs_on(window).path = str(manifest)

    window.send_to_premiere()

    assert "Import navbatga qo'shilmadi: navbat to'la" in str(window.preview_status.cget("text"))


def test_send_to_premiere_queues_command(
    window: WeddingEditorWindow, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _allow_test_license(monkeypatch)
    assert config.output_root is not None
    manifest = config.output_root / "handoff.json"
    manifest.write_text("{}", encoding="utf-8")
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]
    _dialogs_on(window).path = str(manifest)

    window.send_to_premiere()

    status = str(window.preview_status.cget("text"))
    assert "Import buyrug'i navbatga qo'shildi" in status
    assert "abc123" in status


# --- close, preview, diagnostics ------------------------------------------


def test_on_close_blocks_while_working(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    destroyed: list[bool] = []
    monkeypatch.setattr(window.root, "destroy", lambda: destroyed.append(True))
    window.rendering = True

    window.on_close()

    assert destroyed == []
    assert _dialogs_on(window).last[0] == "warning"


def test_cloud_worker_requires_active_cloud_and_signed_license(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    window.cloud_session_store = SimpleNamespace(
        load_session=lambda: ({"base_url": "https://cloud.example"}, "test-token"),
    )

    class FakeConnector:
        subscription_status = "active"

        def __init__(self, _config: object) -> None:
            pass

        def get_license(self) -> dict[str, str]:
            return {"subscription_status": self.subscription_status}

    class FakeRuntime:
        state = "active"
        can_start_jobs = True

        def status(self) -> SimpleNamespace:
            return SimpleNamespace(state=self.state, can_start_jobs=self.can_start_jobs)

    runtime = FakeRuntime()
    monkeypatch.setattr(gui, "CloudConnector", FakeConnector)
    monkeypatch.setattr(gui, "_create_license_runtime", lambda: runtime)

    assert window._cloud_worker_license_active() is True
    runtime.can_start_jobs = False
    assert window._cloud_worker_license_active() is False
    runtime.can_start_jobs = True
    FakeConnector.subscription_status = "past_due"
    assert window._cloud_worker_license_active() is False


def test_build_cloud_worker_registers_handler_but_does_not_start_it(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    window.cloud_session_store = SimpleNamespace(
        load_session=lambda: (
            {"base_url": "https://cloud.example", "device_id": "desktop-test-0001"},
            "test-token",
        ),
    )

    class FakeConnector:
        claim_calls = 0

        def __init__(self, _config: object) -> None:
            pass

        def claim_task(self, *_args: object, **_kwargs: object) -> dict[str, object]:
            type(self).claim_calls += 1
            return {"task": None}

    monkeypatch.setattr(gui, "CloudConnector", FakeConnector)

    worker = window._build_cloud_worker()

    assert worker is not None
    assert worker.enabled is True
    assert FakeConnector.claim_calls == 0


def test_on_close_keeps_window_open_when_cloud_worker_does_not_stop(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    destroyed: list[bool] = []
    monkeypatch.setattr(window.root, "destroy", lambda: destroyed.append(True))
    bridge = FakeBridge()
    window.premiere_bridge = bridge  # type: ignore[assignment]

    class BlockedLifecycle:
        def stop(self) -> bool:
            return False

    window.cloud_worker_lifecycle = BlockedLifecycle()  # type: ignore[assignment]
    window.on_close()

    assert destroyed == []
    assert bridge.stopped is False
    assert _dialogs_on(window).last[0] == "warning"
    assert "Cloud vazifasi davom etmoqda" in str(_dialogs_on(window).last[1][0])


def test_on_close_stops_bridge_and_destroys(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    destroyed: list[bool] = []
    monkeypatch.setattr(window.root, "destroy", lambda: destroyed.append(True))
    bridge = FakeBridge()
    window.premiere_bridge = bridge  # type: ignore[assignment]

    window.on_close()

    assert bridge.stopped is True
    assert window.premiere_bridge is None
    assert destroyed == [True]


def test_open_preview_requires_existing_file(window: WeddingEditorWindow) -> None:
    window.open_preview()

    assert _dialogs_on(window).last[0] == "warning"


def test_open_preview_rejects_non_output_file(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    outside = config.source_roots[0] / "outside.mp4"
    outside.write_bytes(b"x")
    window.preview_path = outside

    window.open_preview()

    assert _dialogs_on(window).last[0] == "error"
    assert "output papkasida emas" in str(_dialogs_on(window).last[1][1])


def test_open_preview_launches_output_file(
    window: WeddingEditorWindow, config: AppConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert config.output_root is not None
    opened: list[str] = []
    monkeypatch.setattr(gui.os, "startfile", lambda path: opened.append(path), raising=False)
    target = config.output_root / "preview.mp4"
    target.write_bytes(b"x")
    window.preview_path = target

    window.open_preview()

    assert opened == [str(target)]


def test_diagnose_renders_checks(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    checks = [
        SimpleNamespace(status="ok", name="Python", detail="3.12"),
        SimpleNamespace(status="warn", name="FFmpeg", detail="yo'q"),
        SimpleNamespace(status="fail", name="Disk", detail="to'la"),
    ]
    monkeypatch.setattr(gui, "run_doctor", lambda _config: checks)

    window.diagnose()

    text = window.diag.get("1.0", "end")
    assert "[PASS] Python: 3.12" in text
    assert "[WARN] FFmpeg: yo'q" in text
    assert "[FAIL] Disk: to'la" in text
    assert "Natija: 1/3" in text
    assert str(window.diag.cget("state")) == "disabled"


def test_diagnose_reports_exception(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_config: object) -> list[object]:
        raise RuntimeError("doctor buzildi")

    monkeypatch.setattr(gui, "run_doctor", boom)

    window.diagnose()

    assert "Diagnostika xatosi: doctor buzildi" in window.diag.get("1.0", "end")
    assert str(window.diag.cget("state")) == "disabled"


# --- splash and launcher ---------------------------------------------------


def test_show_splash_finishes_and_deiconifies(
    tk_root: tk.Tk, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        tk.Toplevel, "after", lambda self, _ms, fn=None, *_a: fn() if fn is not None else None
    )

    gui._show_splash(tk_root)

    assert tk_root.state() == "normal"


def test_launch_gui_requires_output_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gui, "load_config", lambda _path=None: SimpleNamespace(output_root=None))

    with pytest.raises(ConfigError):
        gui.launch_gui()


def test_launch_gui_wires_window_and_mainloop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: dict[str, object] = {}
    config = SimpleNamespace(
        output_root=tmp_path,
        source_roots=(tmp_path,),
        ffmpeg_dir=tmp_path / "missing-ffmpeg",
    )
    fake_root = SimpleNamespace(mainloop=lambda: seen.setdefault("loop", True))

    def fake_load_config(path: Path | None = None) -> SimpleNamespace:
        seen["path"] = path
        return config

    monkeypatch.setattr(gui, "load_config", fake_load_config)
    monkeypatch.setattr(gui, "build_policy", lambda **_kw: seen.setdefault("policy", object()))
    monkeypatch.setattr(
        gui, "install_runtime_audit_hook", lambda policy: seen.setdefault("hook", policy)
    )
    monkeypatch.setattr(gui.tk, "Tk", lambda: fake_root)
    monkeypatch.setattr(
        gui, "WeddingEditorWindow", lambda r, c, p: seen.setdefault("window", (r, c, p))
    )
    monkeypatch.setattr(gui, "_show_splash", lambda r: seen.setdefault("splash", r))

    gui.launch_gui(tmp_path / "local.yaml")

    assert seen["path"] == tmp_path / "local.yaml"
    assert seen["window"][0] is fake_root
    assert seen["splash"] is fake_root
    assert seen["loop"] is True


# --- module level helpers --------------------------------------------------


def test_create_project_rejects_missing_output_root(tmp_path: Path) -> None:
    config = AppConfig(project_root=tmp_path, source_roots=(), output_root=None)

    with pytest.raises(ConfigError):
        gui.create_project(config, "Loyiha")


def test_create_project_falls_back_to_default_slug(config: AppConfig) -> None:
    assert config.output_root is not None
    folder, payload = gui.create_project(config, "😀🎬")

    assert folder.name.endswith("-tuy")
    assert payload["title"] == "😀🎬"



def test_media_folder_selection_generates_index_and_starts_analysis(
    window: WeddingEditorWindow,
    config: AppConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert config.source_roots
    _activate_test_project(window, config)
    started: list[str] = []
    monkeypatch.setattr(
        gui.filedialog,
        "askdirectory",
        lambda **_kwargs: str(config.source_roots[0]),
        raising=False,
    )
    monkeypatch.setattr(
        window,
        "start_ai_core_montage",
        lambda: started.append("started"),
    )

    window.select_media_index()

    assert window.media_index_path is not None
    assert window.media_index_path.is_file()
    assert window.media_index_path.parent.name == "media-indexes"
    assert len(window.video_choice_by_label) == 1
    assert started == ["started"]
    assert (config.source_roots[0] / "original.mp4").read_bytes() == b"original-media-placeholder"
    assert _dialogs_on(window).last[0] == "info"



def test_diagnostic_json_is_created_automatically_without_exposing_exception_text(
    window: WeddingEditorWindow,
    tmp_path: Path,
) -> None:
    from wedding_editor.cloud.session import CloudSessionStore

    window.cloud_session_store = CloudSessionStore(tmp_path / "studio-data")
    window._report_safe_diagnostic(
        "GUI_CALLBACK_FAILED",
        "gui_callback",
        RuntimeError("C:/Users/private/Videos/secret.mp4"),
    )

    reports = list((tmp_path / "studio-data" / "diagnostics").glob("*.json"))
    assert len(reports) == 1
    payload = json.loads(reports[0].read_text(encoding="utf-8"))
    assert payload["error_code"] == "GUI_CALLBACK_FAILED"
    assert payload["action"] == "gui_callback"
    assert "secret.mp4" not in reports[0].read_text(encoding="utf-8")
    assert "C:/Users/private" not in reports[0].read_text(encoding="utf-8")



def test_license_feature_status_distinguishes_selected_and_unselected_modules(
    window: WeddingEditorWindow,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    window.cloud_session_store = SimpleNamespace(
        load_session=lambda: ({"base_url": "https://cloud.example"}, "test-token"),
    )

    class FakeConnector:
        def __init__(self, _config: object) -> None:
            pass

        def get_license(self) -> dict[str, object]:
            return {
                "plan_code": "automatic_montage",
                "subscription_status": "active",
                "selected_features": [
                    "media_analyzer",
                    "scene_intelligence",
                    "synchronization",
                ],
            }

    messages: dict[str, str] = {}
    monkeypatch.setattr(gui, "CloudConnector", FakeConnector)
    monkeypatch.setattr(
        gui.messagebox,
        "showinfo",
        lambda title, message, **_kwargs: messages.update(title=title, message=message),
    )

    window.show_license_features()

    assert "✓ Ishlaydi" in messages["message"]
    assert "◐ Qisman ishlaydi" in messages["message"]
    assert "◷ Jarayonda" in messages["message"]
    assert "✕ Tanlanmagan: litsenziyada yo\u2018q" in messages["message"]
