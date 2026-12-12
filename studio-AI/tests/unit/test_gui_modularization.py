"""A6: GUI modullashtirish uchun headless testlar.

Bu fayl Tk oynasini yaratmaydi. Servis modullari (``gui_project``,
``gui_media``), worker'lar (``gui_workers``), navbat/thread xatolari, eski
``wedding_editor.gui`` import yo'li va public API mosligi tekshiriladi.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import pytest

import wedding_editor.gui as gui
import wedding_editor.gui_media as media
import wedding_editor.gui_project as project
import wedding_editor.gui_render as gui_render
import wedding_editor.gui_workers as workers
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import ConfigError
from wedding_editor.core.policy import ProtectionPolicy, build_policy
from wedding_editor.render.executor import RenderExecutionResult
from wedding_editor.render.plan import RenderInput, RenderJob, RenderPlan
from wedding_editor.render.presets import RenderTarget
from wedding_editor.render.progress import RenderProgress

MEDIA_SCHEMA = "wedding-media-index/1"
_SRC = Path(__file__).resolve().parents[2] / "src"


def _config(tmp_path: Path) -> tuple[AppConfig, Path]:
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    output.mkdir()
    original = source / "original.mp4"
    original.write_bytes(b"synthetic-source-placeholder")
    return AppConfig(project_root=tmp_path, source_roots=(source,), output_root=output), original


def _policy(config: AppConfig) -> ProtectionPolicy:
    assert config.output_root is not None
    return build_policy(sources=config.source_roots, output_root=config.output_root)


def _write_index(
    output: Path,
    *,
    files: list[object],
    schema: str = MEDIA_SCHEMA,
    source_root: Path | None = None,
) -> Path:
    payload: dict[str, object] = {"schema": schema, "files": files}
    if source_root is not None:
        payload["source_root"] = str(source_root)
    path = output / "media_index.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# --- 1. modullar oynasiz import bo'ladi -------------------------------------


def _run_python(code: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(_SRC)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )


def test_service_modules_import_without_tkinter() -> None:
    code = "\n".join(
        (
            "import sys",
            "import wedding_editor.gui_project",
            "import wedding_editor.gui_media",
            "import wedding_editor.gui_workers",
            "import wedding_editor.gui_services",
            "print('tkinter' in sys.modules)",
        )
    )

    result = _run_python(code)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "False"


def test_gui_module_import_does_not_create_tk_root() -> None:
    code = "\n".join(
        (
            "import tkinter",
            "import wedding_editor.gui",
            "print(tkinter._default_root is None)",
        )
    )

    result = _run_python(code)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "True"


# --- 2. project servisi -----------------------------------------------------


class TestProjectService:
    def test_create_project_writes_only_metadata(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        before = original.read_bytes()

        folder, payload = project.create_project(
            config, "Samandar va Malika", now=datetime(2026, 11, 14, 10, 30)
        )

        assert folder.parent == config.output_root
        assert [item.name for item in folder.iterdir()] == ["project.json"]
        assert payload["schema"] == project.PROJECT_SCHEMA
        assert original.read_bytes() == before

    def test_project_rows_skip_broken_and_keep_legacy(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        legacy = config.output_root / "project-1-legacy"
        legacy.mkdir()
        (legacy / "project.json").write_text(
            json.dumps({"schema": project.LEGACY_PROJECT_SCHEMA, "created_at": "2025-01-01"}),
            encoding="utf-8",
        )
        broken = config.output_root / "project-2-broken"
        broken.mkdir()
        (broken / "project.json").write_text("{not json", encoding="utf-8")

        rows = project._project_rows(_policy(config))

        assert [row[0] for row in rows] == [legacy]

    @pytest.mark.parametrize("title", ["", "   ", "x" * 81])
    def test_create_project_rejects_invalid_title(self, tmp_path: Path, title: str) -> None:
        config, _ = _config(tmp_path)

        with pytest.raises(ValueError):
            project.create_project(config, title)

    def test_create_project_requires_output_root(self, tmp_path: Path) -> None:
        config = AppConfig(project_root=tmp_path, source_roots=(), output_root=None)

        with pytest.raises(ConfigError):
            project.create_project(config, "Loyiha")

    def test_slugify_is_headless_and_safe(self) -> None:
        assert project._slugify("Samandar va Malika to'yi") == "samandar-va-malika-to-yi"
        assert project._slugify("\U0001f600\U0001f3ac") == "tuy"


# --- 3. media servisi: o'qish va xato holatlari -----------------------------


class TestMediaService:
    def test_reads_valid_index(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = _write_index(config.output_root, files=[{"extension": ".mp4"}])

        payload = media._read_media_index(index, _policy(config))

        assert payload["schema"] == MEDIA_SCHEMA
        assert payload["files"] == [{"extension": ".mp4"}]

    def test_rejects_index_outside_output(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        index = _write_index(config.source_roots[0], files=[])

        with pytest.raises(ValueError, match="output"):
            media._read_media_index(index, _policy(config))

    def test_rejects_unknown_schema(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = _write_index(config.output_root, files=[], schema="other/1")

        with pytest.raises(ValueError, match="sxemasi"):
            media._read_media_index(index, _policy(config))

    @pytest.mark.parametrize("files", ["not-a-list", ["ok", 5], None])
    def test_rejects_invalid_files_list(self, tmp_path: Path, files: object) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = _write_index(config.output_root, files=files)  # type: ignore[arg-type]

        with pytest.raises(ValueError, match="files"):
            media._read_media_index(index, _policy(config))

    def test_rejects_oversized_index(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = config.output_root / "huge.json"
        with index.open("wb") as handle:
            handle.truncate(50 * 1024 * 1024 + 1)

        with pytest.raises(ValueError, match="50 MB"):
            media._read_media_index(index, _policy(config))

    def test_summary_counts_media_and_ignores_bad_durations(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = _write_index(
            config.output_root,
            files=[
                {"extension": ".mp4", "duration_seconds": "12.5"},
                {"extension": ".mov", "duration_seconds": "bad"},
                {"extension": ".jpg"},
                {"extension": ".wav"},
            ],
        )

        summary = media.summarize_media_index(index, _policy(config))

        assert summary == {
            "videos": 2,
            "photos": 1,
            "audio": 1,
            "total": 4,
            "video_duration_seconds": 12.5,
        }

    def test_build_video_choices_filters_and_labels(self) -> None:
        files: list[object] = [
            {
                "id": "m1",
                "relative_path": "camera/clip.mp4",
                "extension": ".mp4",
                "duration_seconds": 2.5,
            },
            {"id": "p1", "relative_path": "a.jpg", "extension": ".jpg"},
            {"extension": ".mov", "duration_seconds": "x"},
            "not-a-record",
        ]

        choices = media.build_video_choices(files)

        assert list(choices) == ["clip.mp4  |  2.50s  |  m1", "  |  0.00s  |  "]
        assert choices["clip.mp4  |  2.50s  |  m1"]["id"] == "m1"

    def test_count_video_records_includes_auto_extensions(self) -> None:
        files: list[object] = [
            {"extension": ".MP4"},
            {"extension": ".mts"},
            {"extension": ".m2ts"},
            {"extension": ".jpg"},
            "not-a-record",
        ]

        assert media.count_video_records(files) == 3

    def test_resolve_indexed_source_rejects_traversal(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        payload: dict[str, object] = {"source_root": str(config.source_roots[0])}
        record: dict[str, object] = {
            "relative_path": "../output/forbidden.mp4",
            "extension": ".mp4",
            "size_bytes": original.stat().st_size,
        }

        with pytest.raises(ValueError, match="tashqariga"):
            media._resolve_indexed_source(payload, record, _policy(config))

    def test_resolve_indexed_source_rejects_size_mismatch(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        payload: dict[str, object] = {"source_root": str(config.source_roots[0])}
        record: dict[str, object] = {
            "relative_path": "original.mp4",
            "extension": ".mp4",
            "size_bytes": original.stat().st_size + 1,
        }

        with pytest.raises(ValueError, match="hajmi"):
            media._resolve_indexed_source(payload, record, _policy(config))

    def test_render_rejects_unknown_media_id_before_any_tool(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        assert config.output_root is not None
        index = _write_index(config.output_root, files=[], source_root=config.source_roots[0])
        called: list[object] = []

        def forbidden_runner(*args: object, **kwargs: object) -> object:
            called.append((args, kwargs))
            raise AssertionError("runner chaqirilmasligi kerak")

        with pytest.raises(ValueError, match="topilmadi"):
            media.render_single_clip_preview(
                index,
                "missing",
                config,
                _policy(config),
                runner=forbidden_runner,  # type: ignore[arg-type]
                reader_factory=lambda _policy: object(),  # type: ignore[arg-type,return-value]
                pinned_loader=lambda _path: object(),  # type: ignore[arg-type,return-value]
            )
        assert called == []


# --- 4. worker'lar: muvaffaqiyat va xato ------------------------------------


class TestWorkers:
    def test_render_worker_success(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        output = tmp_path / "preview.mp4"
        results: queue.Queue[workers.RenderResult] = queue.Queue()
        seen: list[tuple[object, ...]] = []

        def renderer(*args: object) -> Path:
            seen.append(args)
            return output

        workers.run_render_worker(
            tmp_path / "index.json",
            "clip-1",
            config,
            _policy(config),
            results,
            renderer=renderer,
        )

        assert results.get_nowait() == (True, output)
        assert seen == [(tmp_path / "index.json", "clip-1", config, _policy(config))]

    def test_render_worker_error_is_delivered(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        failure = RuntimeError("render failed")
        results: queue.Queue[workers.RenderResult] = queue.Queue()

        def renderer(*_args: object) -> Path:
            raise failure

        workers.run_render_worker(
            tmp_path / "index.json", "clip-1", config, _policy(config), results, renderer=renderer
        )

        succeeded, error = results.get_nowait()
        assert succeeded is False
        assert error is failure

    def test_auto_worker_success(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        results: queue.Queue[workers.AutoResult] = queue.Queue()
        captured: dict[str, object] = {}

        def pipeline(_path: Path, **kwargs: object) -> dict[str, object]:
            captured.update(kwargs)
            return {"premiere_xml": "x.xml"}

        workers.run_auto_worker(
            tmp_path / "index.json",
            config,
            _policy(config),
            "wedding_default",
            results,
            pipeline=pipeline,
        )

        assert results.get_nowait() == (True, {"premiere_xml": "x.xml"})
        assert captured["profile_id"] == "wedding_default"
        assert captured["config"] is config

    def test_auto_worker_error_is_delivered(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        failure = ValueError("pipeline failed")
        results: queue.Queue[workers.AutoResult] = queue.Queue()

        def pipeline(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise failure

        workers.run_auto_worker(
            tmp_path / "index.json",
            config,
            _policy(config),
            "p",
            results,
            pipeline=pipeline,
        )

        succeeded, error = results.get_nowait()
        assert succeeded is False
        assert error is failure


# --- 5. thread va queue bilan ishlash --------------------------------------


class TestThreadAndQueue:
    def test_render_roundtrip_across_thread(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        output = tmp_path / "preview.mp4"
        results: queue.Queue[workers.RenderResult] = queue.Queue()
        names: list[str] = []

        def renderer(*_args: object) -> Path:
            names.append(threading.current_thread().name)
            return output

        thread = threading.Thread(
            target=workers.run_render_worker,
            args=(tmp_path / "index.json", "clip-1", config, _policy(config), results),
            kwargs={"renderer": renderer},
            name="a6-test-render",
            daemon=True,
        )
        assert results.empty()

        thread.start()
        thread.join(timeout=10)

        assert thread.is_alive() is False
        assert names == ["a6-test-render"]
        assert results.get_nowait() == (True, output)
        with pytest.raises(queue.Empty):
            results.get_nowait()

    def test_auto_failure_never_escapes_worker_thread(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        results: queue.Queue[workers.AutoResult] = queue.Queue()
        errors: list[BaseException] = []

        def pipeline(*_args: object, **_kwargs: object) -> dict[str, object]:
            raise MemoryError("synthetic")

        def target() -> None:
            try:
                workers.run_auto_worker(
                    tmp_path / "i.json",
                    config,
                    _policy(config),
                    "p",
                    results,
                    pipeline=pipeline,
                )
            except BaseException as exc:  # pragma: no cover - faqat regressiya qo'riqchisi
                errors.append(exc)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout=10)

        assert errors == []
        succeeded, error = results.get_nowait()
        assert succeeded is False
        assert isinstance(error, MemoryError)


# --- 6. eski gui.py import yo'li va public API mosligi ---------------------


_PUBLIC_API = {
    "LEGACY_PROJECT_SCHEMA",
    "PROJECT_SCHEMA",
    "WeddingEditorWindow",
    "_project_rows",
    "_read_media_index",
    "_resolve_indexed_source",
    "_show_splash",
    "_slugify",
    "create_project",
    "launch_gui",
    "render_single_clip_preview",
    "summarize_media_index",
}


class TestGuiFacadeCompatibility:
    def test_public_api_names_exist(self) -> None:
        assert set(dir(gui)) >= _PUBLIC_API

    def test_project_and_media_symbols_are_same_objects(self) -> None:
        assert gui.PROJECT_SCHEMA is project.PROJECT_SCHEMA
        assert gui.LEGACY_PROJECT_SCHEMA is project.LEGACY_PROJECT_SCHEMA
        assert gui.create_project is project.create_project
        assert gui._project_rows is project._project_rows
        assert gui._slugify is project._slugify
        assert gui._read_media_index is media._read_media_index
        assert gui._resolve_indexed_source is media._resolve_indexed_source
        assert gui.summarize_media_index is media.summarize_media_index

    def test_render_facade_passes_current_dependencies(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config, _ = _config(tmp_path)
        policy = _policy(config)
        captured: dict[str, object] = {}
        expected = tmp_path / "out.mp4"

        def fake_render(
            index_path: Path,
            media_id: str,
            got_config: AppConfig,
            got_policy: ProtectionPolicy,
            **kwargs: object,
        ) -> Path:
            captured["args"] = (index_path, media_id, got_config, got_policy)
            captured.update(kwargs)
            return expected

        monkeypatch.setattr(media, "render_single_clip_preview", fake_render)

        result = gui.render_single_clip_preview(
            tmp_path / "index.json", "m1", config, policy, max_duration_seconds=5.0
        )

        assert result == expected
        assert captured["args"] == (tmp_path / "index.json", "m1", config, policy)
        assert captured["max_duration_seconds"] == 5.0
        assert captured["runner"] is gui.run_tool
        assert captured["reader_factory"] is gui.SourceReader
        assert captured["pinned_loader"] is gui.load_pinned_tools

    def test_window_workers_delegate_to_service(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        render_results: queue.Queue[workers.RenderResult] = queue.Queue()
        auto_results: queue.Queue[workers.AutoResult] = queue.Queue()

        gui.WeddingEditorWindow._render_worker(
            tmp_path / "i.json",
            "m1",
            config,
            _policy(config),
            render_results,
            # bu yerda renderer ishlatilmaydi: monkeypatchsiz chaqiruv real tool'ga
            # tegmasligi uchun faqat xato yo'lini tekshiramiz
        )

        succeeded, error = render_results.get_nowait()
        assert succeeded is False
        assert isinstance(error, (OSError, ValueError))
        assert auto_results.empty()


# --- 7. GUI yordamchilari tk.Tk() siz --------------------------------------


class TestHeadlessGuiHelpers:
    def test_slugify_and_video_choices_need_no_window(self) -> None:
        assert project._slugify("Ali va Vali") == "ali-va-vali"
        assert media.build_video_choices([]) == {}

    def test_count_video_records_need_no_window(self) -> None:
        assert media.count_video_records([{"extension": ".mp4"}]) == 1


# --- 8. xavfsizlik siyosati bilan moslik -----------------------------------


class TestSecurityPolicyCompatibility:
    def test_project_creation_stays_inside_output(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        before = original.read_bytes()

        folder, _ = project.create_project(config, "Himoya testi")

        assert config.output_root is not None
        assert folder.is_relative_to(config.output_root)
        assert _policy(config).role_of(folder) is not None
        assert original.read_bytes() == before

    def test_media_index_cannot_escape_output(self, tmp_path: Path) -> None:
        config, _ = _config(tmp_path)
        index = _write_index(config.source_roots[0], files=[])

        with pytest.raises(ValueError):
            media.summarize_media_index(index, _policy(config))

    def test_indexed_source_cannot_escape_source_root(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        payload: dict[str, object] = {"source_root": str(config.source_roots[0])}
        record: dict[str, object] = {
            "relative_path": "../../secret.mp4",
            "extension": ".mp4",
            "size_bytes": original.stat().st_size,
        }

        with pytest.raises(ValueError):
            media._resolve_indexed_source(payload, record, _policy(config))

    def test_source_file_stays_read_only_during_project_service(self, tmp_path: Path) -> None:
        config, original = _config(tmp_path)
        stat_before = original.stat()
        project.create_project(config, "Read-only manba")

        stat_after = original.stat()
        assert stat_after.st_size == stat_before.st_size
        assert stat_after.st_mtime_ns == stat_before.st_mtime_ns


# --- 7. RenderJob manifest loader and background worker --------------------


def _render_job_fixture(tmp_path: Path) -> tuple[ProtectionPolicy, Path, RenderJob]:
    config, source = _config(tmp_path)
    assert config.output_root is not None
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    plan = RenderPlan(
        profile_id="social_reels",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="social_reels", width=1920, height=1080, fps_num=25, fps_den=1
        ),
        sequence_fps_num=25,
        sequence_fps_den=1,
        total_frames=100,
        inputs=(
            RenderInput(
                clip_id="clip-1",
                media_id="media-1",
                source_path=str(source),
                source_sha256=digest,
                video_stream_id="v:0",
                source_in_frames=0,
                source_out_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=100,
            ),
        ),
    )
    job = RenderJob(
        job_id="gui-render-job",
        plan=plan,
        output_path=str(config.output_root / "auto-edit" / "final.mp4"),
    )
    manifest_dir = config.output_root / "auto-edit"
    manifest_dir.mkdir()
    manifest = manifest_dir / "render_job.json"
    manifest.write_text(job.model_dump_json(), encoding="utf-8")
    return _policy(config), manifest, job


def test_render_job_manifest_loader_accepts_only_valid_output_manifest(tmp_path: Path) -> None:
    policy, manifest, expected = _render_job_fixture(tmp_path)

    actual = gui_render.load_render_job_manifest(manifest, policy)

    assert actual == expected


def test_render_job_manifest_loader_rejects_manifest_outside_output(tmp_path: Path) -> None:
    policy, _manifest, _job = _render_job_fixture(tmp_path)
    outside = policy.sources[0] / "render_job.json"
    outside.write_text("{}", encoding="utf-8")

    with pytest.raises(PermissionError, match="OUTPUT"):
        gui_render.load_render_job_manifest(outside, policy)


def test_render_job_manifest_loader_never_overwrites_existing_output(tmp_path: Path) -> None:
    policy, manifest, job = _render_job_fixture(tmp_path)
    Path(job.output_path).write_bytes(b"existing-output")

    with pytest.raises(FileExistsError, match="Ustidan yozish"):
        gui_render.load_render_job_manifest(manifest, policy)


def test_render_job_worker_queues_progress_and_success(tmp_path: Path) -> None:
    policy, _manifest, job = _render_job_fixture(tmp_path)
    events: queue.Queue[tuple[str, object]] = queue.Queue()
    output = Path(job.output_path)
    receipt = output.parent / "render-receipts" / "gui-render-job.json"
    progress = RenderProgress(
        frame=50, fps=25.0, out_time_us=2_000_000, speed=1.0, percent=50.0, ended=False
    )
    result = RenderExecutionResult(
        job_id=job.job_id,
        output_path=output,
        output_sha256="a" * 64,
        output_size_bytes=123,
        frame_count=100,
        duration_seconds=4.0,
        preset_id="h264_delivery",
        ffmpeg_version="synthetic",
        receipt_path=receipt,
    )

    def renderer(_job: RenderJob, _policy: ProtectionPolicy, *, progress_callback):
        progress_callback(progress)
        return result

    workers.run_render_job_worker(job, policy, events, renderer=renderer)

    assert events.get_nowait() == ("progress", progress)
    assert events.get_nowait() == ("completed", result)
    assert events.empty()


def test_render_job_worker_queues_failure(tmp_path: Path) -> None:
    policy, _manifest, job = _render_job_fixture(tmp_path)
    events: queue.Queue[tuple[str, object]] = queue.Queue()
    failure = RuntimeError("synthetic render failure")

    def renderer(_job: RenderJob, _policy: ProtectionPolicy, *, progress_callback):
        raise failure

    workers.run_render_job_worker(job, policy, events, renderer=renderer)

    assert events.get_nowait() == ("failed", failure)
