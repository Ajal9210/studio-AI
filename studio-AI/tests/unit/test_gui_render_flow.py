from __future__ import annotations

import hashlib
import tkinter as tk
from pathlib import Path

import pytest

import wedding_editor.gui as gui
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.render.executor import RenderExecutionResult
from wedding_editor.render.plan import RenderInput, RenderJob, RenderPlan
from wedding_editor.render.presets import RenderTarget
from wedding_editor.render.progress import RenderProgress


class _Dialogs:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.calls: list[tuple[object, ...]] = []

    def askyesno(self, *args: object, **_kwargs: object) -> bool:
        self.calls.append(args)
        return self.answer

    def showinfo(self, *_args: object, **_kwargs: object) -> None:
        return None

    def showerror(self, *_args: object, **_kwargs: object) -> None:
        return None

    def showwarning(self, *_args: object, **_kwargs: object) -> None:
        return None


@pytest.fixture
def render_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    source_file = source / "synthetic-camera.mp4"
    source_file.write_bytes(b"synthetic-camera-only")
    config = AppConfig(project_root=tmp_path, source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)

    root = tk.Tk()
    root.withdraw()
    dialogs = _Dialogs()
    monkeypatch.setattr(gui, "messagebox", dialogs)
    window = gui.WeddingEditorWindow(root, config, policy)
    yield window, dialogs, source_file, output
    root.destroy()


def test_gui_auto_result_to_render_button_to_completed_mp4(
    render_window, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, dialogs, source_file, output_root = render_window
    source_hash = hashlib.sha256(source_file.read_bytes()).hexdigest()
    job_dir = output_root / "auto-edit-synthetic"
    job_dir.mkdir()
    output_path = job_dir / "final.mp4"
    manifest_path = job_dir / "render_job.json"
    xml_path = job_dir / "premiere_import.xml"
    xml_path.write_text("<xmeml/>", encoding="utf-8")

    job = RenderJob(
        job_id="gui-flow-synthetic",
        plan=RenderPlan(
            profile_id="social_reels",
            preset_id="h264_delivery",
            target=RenderTarget(
                profile_id="social_reels",
                width=1920,
                height=1080,
                fps_num=25,
                fps_den=1,
            ),
            sequence_fps_num=25,
            sequence_fps_den=1,
            total_frames=100,
            inputs=(
                RenderInput(
                    clip_id="synthetic-clip",
                    media_id="synthetic-media",
                    source_path=str(source_file),
                    source_sha256=source_hash,
                    video_stream_id="v:0",
                    source_in_frames=0,
                    source_out_frames=100,
                    source_fps_num=25,
                    source_fps_den=1,
                    record_in_frames=0,
                    record_out_frames=100,
                ),
            ),
        ),
        output_path=str(output_path),
    )
    manifest_path.write_text(job.model_dump_json(), encoding="utf-8")

    window.auto_results.put(
        (
            True,
            {
                "premiere_xml": str(xml_path),
                "source_files": 1,
                "shots": 3,
                "selected_shots": 2,
                "duration_seconds": 4.0,
                "sync_status": "skipped_by_profile",
                "music_included": False,
                "render_job": {
                    "ready": True,
                    "manifest": str(manifest_path),
                    "blockers": [],
                },
            },
        )
    )
    window._poll_auto_result()

    assert window.render_job_manifest_path == manifest_path.resolve()
    assert str(window.render_job_button.cget("state")) == "normal"
    assert window.auto_xml_path == xml_path

    progress = RenderProgress(
        frame=50,
        fps=25.0,
        out_time_us=2_000_000,
        speed=1.0,
        percent=50.0,
        ended=False,
    )
    receipt = output_root / "render-receipts" / "gui-flow-synthetic.json"
    result = RenderExecutionResult(
        job_id=job.job_id,
        output_path=output_path,
        output_sha256="a" * 64,
        output_size_bytes=12345,
        frame_count=100,
        duration_seconds=4.0,
        preset_id="h264_delivery",
        ffmpeg_version="synthetic-test",
        receipt_path=receipt,
    )

    def fake_worker(got_job, _policy, events) -> None:
        assert got_job == job
        events.put(("progress", progress))
        events.put(("completed", result))

    monkeypatch.setattr(gui.WeddingEditorWindow, "_render_job_worker", staticmethod(fake_worker))
    window.start_render_job()
    assert len(dialogs.calls) == 1
    assert window.rendering is True
    assert window.render_job_thread is not None
    window.render_job_thread.join(timeout=5)
    assert window.render_job_thread.is_alive() is False

    window._poll_render_job_result()

    assert window.rendering is False
    assert window.preview_path == output_path
    assert window.render_progress_var.get() == 100.0
    assert str(window.open_button.cget("state")) == "normal"
    assert str(window.render_job_button.cget("state")) == "disabled"
    assert "YAKUNIY VIDEO TAYYOR" in str(window.preview_status.cget("text"))
    assert "Audio QC: PASS" in str(window.preview_status.cget("text"))
