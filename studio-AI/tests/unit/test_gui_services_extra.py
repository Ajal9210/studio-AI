"""Unit tests for headless GUI services and extended auto worker options."""

from __future__ import annotations

import json
import queue
from pathlib import Path

from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.gui_services import (
    build_capabilities_summary,
    enqueue_and_run_render_service,
    format_license_summary,
    format_qc_summary,
    list_render_queue_summary,
    resume_job_service,
)
from wedding_editor.gui_workers import run_auto_worker
from wedding_editor.orchestration import JobCheckpoint, JobState, save_checkpoint
from wedding_editor.render.plan import RenderInput, RenderJob, RenderPlan
from wedding_editor.render.presets import RenderTarget


def _render_job_file(tmp_path: Path) -> tuple[AppConfig, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "clip.mp4"
    clip.write_bytes(b"video-bytes")
    plan = RenderPlan(
        profile_id="wedding_cinematic",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="wedding_cinematic",
            width=1920,
            height=1080,
            fps_num=25,
            fps_den=1,
        ),
        sequence_fps_num=25,
        sequence_fps_den=1,
        total_frames=50,
        inputs=(
            RenderInput(
                clip_id="c1",
                media_id="m1",
                source_path=str(clip.resolve()),
                source_sha256="a" * 64,
                video_stream_id="v:0",
                source_in_frames=0,
                source_out_frames=50,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=50,
            ),
        ),
    )
    job = RenderJob(
        job_id="gui-queue-job-1",
        plan=plan,
        output_path=str((output / "final.mp4").resolve()),
    )
    job_path = output / "render_job.json"
    job_path.write_text(json.dumps(job.model_dump(mode="json")), encoding="utf-8")
    return AppConfig(source_roots=(source,), output_root=output), job_path


def test_enqueue_and_list_render_queue_service(tmp_path: Path) -> None:
    config, job_path = _render_job_file(tmp_path)
    assert config.output_root is not None
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)

    assert list_render_queue_summary(config, policy) == "Render navbati bo'sh."
    res = enqueue_and_run_render_service(
        job_path,
        config=config,
        policy=policy,
        run_immediately=False,
    )
    assert res["job_id"] == "gui-queue-job-1"
    assert res["state"] == "queued"
    summary = list_render_queue_summary(config, policy)
    assert "gui-queue-job-1 | queued | 0% | h264_delivery" in summary


def test_format_qc_and_capabilities_and_license_summaries(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    qc_path = output / "qc_report.json"
    qc_path.write_text(
        json.dumps(
            {
                "status": "passed",
                "delivery_allowed": True,
                "error_count": 0,
                "warning_count": 1,
                "checks_passed": ["lufs", "duration"],
            }
        ),
        encoding="utf-8",
    )
    qc_text = format_qc_summary(qc_path)
    assert "QC holat: passed" in qc_text
    assert "lufs, duration" in qc_text

    config = AppConfig(source_roots=(), output_root=output)
    caps_text = build_capabilities_summary(config, "wedding_cinematic")
    assert "Profil: wedding_cinematic" in caps_text

    lic_text = format_license_summary(license_dir=tmp_path / "lic")
    assert "Qurilma ID:" in lic_text


def test_run_auto_worker_forwards_subtitle_language_and_transcript(tmp_path: Path) -> None:
    config = AppConfig(source_roots=(tmp_path,), output_root=tmp_path)
    policy = build_policy(sources=(tmp_path,), output_root=tmp_path)
    seen: dict[str, object] = {}

    def fake_pipeline(index_path: Path, **kwargs: object) -> dict[str, object]:
        seen["index_path"] = index_path
        seen.update(kwargs)
        return {"ok": True}

    results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()
    tr_path = tmp_path / "transcript.json"
    run_auto_worker(
        tmp_path / "media_index.json",
        config,
        policy,
        "motion_design",
        results,
        pipeline=fake_pipeline,
        subtitle_language="ru",
        transcript_path=tr_path,
    )
    ok, payload = results.get_nowait()
    assert ok is True
    assert payload == {"ok": True}
    assert seen["subtitle_language"] == "ru"
    assert seen["transcript_path"] == tr_path


def test_resume_job_service_delegates_cleanly(tmp_path: Path, monkeypatch) -> None:
    config = AppConfig(source_roots=(tmp_path,), output_root=tmp_path)
    policy = build_policy(sources=(tmp_path,), output_root=tmp_path)
    cp = JobCheckpoint(
        job_id="job-resume-1",
        index_path=str(tmp_path / "media_index.json"),
        profile_id="wedding_cinematic",
        job_state=JobState.COMPLETED,
    )
    cp_path = tmp_path / "orchestration_checkpoint.json"
    save_checkpoint(cp_path, cp)
    monkeypatch.setattr(
        "wedding_editor.gui_services.resume_auto_job",
        lambda *_a, **_k: ({"status": "ok"}, cp),
    )
    res = resume_job_service(cp_path, tmp_path / "media_index.json", config=config, policy=policy)
    assert res["job_id"] == "job-resume-1"
    assert res["job_state"] == "completed"


def test_check_job_license_gate_enforces_all_eight_profiles(monkeypatch, tmp_path: Path) -> None:
    from types import SimpleNamespace
    from wedding_editor.core.creative_profiles import load_profile_catalog
    from wedding_editor.gui_services import _PROFILE_TO_CAPABILITY, check_job_license_gate

    monkeypatch.delenv("STUDIO_AI_SKIP_LICENSE_CHECK", raising=False)
    catalog = load_profile_catalog()
    assert len(catalog.profiles) == 8

    for profile_id in catalog.profiles:
        expected_cap = _PROFILE_TO_CAPABILITY.get(profile_id)
        assert expected_cap is not None, f"Missing capability mapping for {profile_id}"

        monkeypatch.setattr(
            "wedding_editor.gui_services.evaluate_local_license",
            lambda **_k: SimpleNamespace(
                can_start_jobs=True,
                state="active",
                plan="yearly",
                features=("profile.wedding",),
            ),
        )
        allowed_other, _ = check_job_license_gate(profile_id, license_dir=tmp_path)
        if profile_id == "wedding_cinematic":
            assert allowed_other is True
        else:
            assert allowed_other is False

        monkeypatch.setattr(
            "wedding_editor.gui_services.evaluate_local_license",
            lambda cap=expected_cap, **_k: SimpleNamespace(
                can_start_jobs=True,
                state="active",
                plan="yearly",
                features=(cap,),
            ),
        )
        allowed_match, _ = check_job_license_gate(profile_id, license_dir=tmp_path)
        assert allowed_match is True
