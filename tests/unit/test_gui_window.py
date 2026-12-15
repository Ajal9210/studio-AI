"""Real Tk widget tests for :class:`wedding_editor.gui.WeddingEditorWindow`.

Bu testlar oynani ``withdraw()`` qilingan ildiz ustida quradi (displey talab
qilinmaydi, lekin Windows'da real Tk ishlaydi) va foydalanuvchi o'rniga
dialog/thread/polling chegaralarini boshqaradi. Manba kod o'zgarmaydi.
"""

from __future__ import annotations

import contextlib
import json
import queue
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from types import SimpleNamespace
from uuid import uuid4

import pytest

import wedding_editor.gui as gui
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import ConfigError
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.orchestration.contracts import StageResult, StageStatus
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
    root = tk.Tk()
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
    assert str(window.send_source_premiere_button.cget("state")) == "disabled"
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
    window.select_media_index()

    assert window.media_index_path is None
    assert _dialogs_on(window).last[0] == "openfilename"


def test_select_media_index_rejects_invalid_payload(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    bad = config.output_root / "bad.json"
    bad.write_text(json.dumps({"schema": "other"}), encoding="utf-8")
    _dialogs_on(window).path = str(bad)

    window.select_media_index()

    assert window.media_index_path is None
    assert _dialogs_on(window).last[0] == "error"


def test_select_media_index_summarizes_videos_photos_audio(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    source = config.source_roots[0]
    records: list[dict[str, object]] = [
        _video_record("m1"),
        {"id": "p1", "relative_path": "a.jpg", "extension": ".jpg"},
        {"id": "a1", "relative_path": "b.wav", "extension": ".wav", "duration_seconds": "x"},
    ]
    index = _write_index(config.output_root, source, records)
    _dialogs_on(window).path = str(index)

    window.select_media_index()

    assert window.media_index_path == index
    assert len(window.video_choice_by_label) == 1
    assert window.video_combo.cget("values") == tuple(window.video_choice_by_label)
    assert "3 yozuv" in str(window.media_status.cget("text"))
    assert _dialogs_on(window).last[0] == "info"


def test_select_media_index_without_videos_sets_hint(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    index = _write_index(
        config.output_root,
        config.source_roots[0],
        [{"id": "p1", "relative_path": "a.jpg", "extension": ".jpg"}],
    )
    _dialogs_on(window).path = str(index)

    window.select_media_index()

    assert window.video_choice_by_label == {}
    assert window.video_combo.get() == "Indeksda video klip topilmadi"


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


def test_start_ai_core_montage_requires_index(window: WeddingEditorWindow) -> None:
    window.start_ai_core_montage()

    assert "Avval media indeksini tanlang" in str(window.preview_status.cget("text"))


def test_start_ai_core_montage_respects_user_decline(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    index = _write_index(config.output_root, config.source_roots[0], [_video_record()])
    window.media_index_path = index
    _dialogs_on(window).answer = False

    window.start_ai_core_montage()

    assert window.auto_running is False
    assert window.ai_core_thread is None
    assert _dialogs_on(window).last[0] == "askyesno"


def test_ai_core_worker_returns_reviewable_xml(
    window: WeddingEditorWindow,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = build_policy(sources=(source,), output_root=output)
    writer = SafeWriter(output)
    xml_ref = "premiere/StudioAI_AI_Edit_Timeline.xml"
    source_xml_ref = "premiere/StudioAI_Multicam_Source_Timeline.xml"
    stage = StageResult(
        module_id="editing_engine",
        status=StageStatus.COMPLETED,
        output_refs=(xml_ref,),
        implementation_version="test",
    )

    def fake_run_profile_job(
        _request,
        *,
        config,
        index_path,
        policy,
        writer,
        checkpoint_callback,
        progress_callback,
    ):
        writer.write_text(
            xml_ref,
            '<?xml version="1.0"?><xmeml version="5"><sequence/></xmeml>',
        )
        writer.write_text(
            source_xml_ref,
            '<?xml version="1.0"?><xmeml version="5"><sequence/></xmeml>',
        )
        writer.write_json(
            "quality_inspection.json",
            {
                "timeline_mode": "ai_multicam_cut_with_source_sequence",
                "source_timeline_xml": source_xml_ref,
                "multicamera_source_timeline_exported": True,
                "ai_edit_cut_applied": True,
                "sync_status": "synchronized",
            },
        )
        return SimpleNamespace(
            job_id=uuid4(),
            state=SimpleNamespace(value="ready_for_review"),
            stage_results=(stage,),
        )

    monkeypatch.setattr(gui, "run_profile_job", fake_run_profile_job)
    results: queue.Queue[tuple[str, object]] = queue.Queue()

    WeddingEditorWindow._ai_core_worker(
        tmp_path / "media_index.json",
        source,
        window.config,
        policy,
        "wedding_cinematic",
        writer,
        results,
    )

    event, payload = results.get_nowait()
    assert event == "complete"
    assert isinstance(payload, dict)
    assert payload["timeline_mode"] == "ai_multicam_cut_with_source_sequence"
    assert payload["ai_edit_cut_applied"] is True
    report = json.loads(writer.path("ai_core_report.json").read_text(encoding="utf-8"))
    assert report["premiere_import_applied"] is False
    assert report["source_media_modified"] is False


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


def test_poll_ai_core_result_enables_premiere_handoff(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    xml = config.output_root / "ai-core-multicam.xml"
    source_xml = config.output_root / "ai-core-source.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence/></xmeml>',
        encoding="utf-8",
    )
    source_xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence/></xmeml>',
        encoding="utf-8",
    )
    window.auto_running = True
    window.ai_core_results.put(
        (
            "complete",
            {
                "premiere_xml": str(xml),
                "source_timeline_xml": str(source_xml),
                "timeline_mode": "ai_multicam_cut_with_source_sequence",
                "multicamera_source_timeline_exported": True,
                "ai_edit_cut_applied": True,
                "camera_angle_selection_method": "synchronized_visual_quality_heuristic",
                "camera_angle_switch_count": 1,
                "ai_edit_audio_included": True,
                "ai_edit_audio_clip_count": 2,
                "ai_edit_audio_coverage_ratio": 0.75,
                "sync_status": "synchronized",
                "output_root": str(config.output_root),
            },
        )
    )

    window._poll_ai_core_result()

    assert window.auto_running is False
    assert window.auto_xml_path == xml
    assert str(window.send_premiere_button.cget("state")) == "normal"
    assert window.source_xml_path == source_xml
    assert str(window.send_source_premiere_button.cget("state")) == "normal"
    assert "AI final camera cut: ha" in str(window.preview_status.cget("text"))
    assert "synchronized_visual_quality_heuristic" in str(
        window.preview_status.cget("text")
    )
    assert "Original audio: bor" in str(window.preview_status.cget("text"))
    assert "coverage: 75%" in str(window.preview_status.cget("text"))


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


class FakeBridge:
    def __init__(self) -> None:
        self.token = "test-token"
        self.stopped = False

    def start(self) -> tuple[str, int]:
        return ("127.0.0.1", 8123)

    def stop(self) -> None:
        self.stopped = True

    def enqueue_import_xml(self, path: str) -> dict[str, str]:
        return {"id": "abc123", "path": path}


def test_start_premiere_bridge_success(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gui, "PremiereBridge", lambda _root: FakeBridge())

    window.start_premiere_bridge()

    assert isinstance(window.premiere_bridge, FakeBridge)
    assert str(window.bridge_button.cget("state")) == "disabled"
    status = str(window.preview_status.cget("text"))
    assert "127.0.0.1:8123" in status
    assert "test-token" in status


def test_start_premiere_bridge_is_idempotent(window: WeddingEditorWindow) -> None:
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]

    window.start_premiere_bridge()

    assert "allaqachon ishlayapti" in str(window.preview_status.cget("text"))


def test_start_premiere_bridge_reports_os_error(
    window: WeddingEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_root: object) -> FakeBridge:
        raise OSError("port band")

    monkeypatch.setattr(gui, "PremiereBridge", boom)

    window.start_premiere_bridge()

    assert window.premiere_bridge is None
    assert "Bridge ishga tushmadi: port band" in str(window.preview_status.cget("text"))


def test_send_source_to_premiere_requires_bridge(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    source_xml = config.output_root / "source.xml"
    source_xml.write_text("<xmeml/>", encoding="utf-8")
    window.source_xml_path = source_xml

    window.send_source_to_premiere()

    assert "Avval Premiere Bridge'ni yoqing" in str(window.preview_status.cget("text"))


def test_send_source_to_premiere_queues_command(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    source_xml = config.output_root / "source.xml"
    source_xml.write_text("<xmeml/>", encoding="utf-8")
    bridge = FakeBridge()
    window.premiere_bridge = bridge  # type: ignore[assignment]
    window.source_xml_path = source_xml

    window.send_source_to_premiere()

    assert "Multicam source XML Premiere paneliga yuborildi" in str(
        window.preview_status.cget("text")
    )


def test_send_to_premiere_requires_bridge(window: WeddingEditorWindow) -> None:
    window.send_to_premiere()

    assert "Avval Premiere Bridge'ni yoqing" in str(window.preview_status.cget("text"))


def test_send_to_premiere_requires_xml(window: WeddingEditorWindow) -> None:
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]

    window.send_to_premiere()

    assert "Premiere XML topilmadi" in str(window.preview_status.cget("text"))


def test_send_to_premiere_reports_enqueue_error(
    window: WeddingEditorWindow, config: AppConfig
) -> None:
    assert config.output_root is not None
    xml = config.output_root / "x.xml"
    xml.write_text("<xmeml/>", encoding="utf-8")
    bridge = FakeBridge()

    def boom(_path: str) -> dict[str, str]:
        raise ValueError("navbat to'la")

    bridge.enqueue_import_xml = boom  # type: ignore[method-assign]
    window.premiere_bridge = bridge  # type: ignore[assignment]
    window.auto_xml_path = xml

    window.send_to_premiere()

    assert "XML uzatilmadi: navbat to'la" in str(window.preview_status.cget("text"))


def test_send_to_premiere_queues_command(window: WeddingEditorWindow, config: AppConfig) -> None:
    assert config.output_root is not None
    xml = config.output_root / "x.xml"
    xml.write_text("<xmeml/>", encoding="utf-8")
    window.premiere_bridge = FakeBridge()  # type: ignore[assignment]
    window.auto_xml_path = xml

    window.send_to_premiere()

    status = str(window.preview_status.cget("text"))
    assert "XML Premiere paneliga yuborildi" in status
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
