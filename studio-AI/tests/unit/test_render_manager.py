"""Tests for RenderManager queue persistence, cancellation and crash recovery."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem
from wedding_editor.core.policy import build_policy
from wedding_editor.render import manager as mgr_mod
from wedding_editor.render.edl_adapter import build_render_job_from_edl
from wedding_editor.render.manager import RenderManager
from wedding_editor.render.plan import RenderJob, ResolvedMediaAsset
from wedding_editor.render.presets import get_render_preset


def _sample_job(tmp_path: Path, job_id: str = "queue-job-1") -> tuple[RenderJob, Path, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir(exist_ok=True)
    output.mkdir(exist_ok=True)
    clip = source / "clip.mp4"
    clip.write_bytes(b"synthetic")

    profile = load_profile_catalog().get("wedding_cinematic")
    preset = get_render_preset("h264_delivery")
    edl = EDL(
        sequence=EDLSchema(
            sequence_fps_num=profile.fps_num,
            sequence_fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        items=(
            TimelineItem(
                media_id="m1",
                src_in_frames=0,
                src_out_frames=50,
                rec_in_frames=0,
                rec_out_frames=50,
                src_fps_num=profile.fps_num,
                src_fps_den=profile.fps_den,
            ),
        ),
    )
    asset = ResolvedMediaAsset(
        media_id="m1",
        media_type="VIDEO",
        source_path=str(clip),
        sha256="a" * 64,
        duration_frames=50,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
        video_stream_id="v:0",
    )
    report = build_render_job_from_edl(
        edl,
        profile=profile,
        preset=preset,
        trusted_media_index={"m1": asset},
        job_id=job_id,
        output_path=str(output / f"{job_id}.mp4"),
    )
    assert report.job is not None
    return report.job, source, output


def test_render_manager_submits_runs_cancels_and_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job1, source, output = _sample_job(tmp_path, "job-1")
    job2, _, _ = _sample_job(tmp_path, "job-2")
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    mgr = RenderManager(output / "queue", config=config, policy=policy)

    e1 = mgr.submit(job1)
    e2 = mgr.submit(job2)
    assert e1.state == "queued"
    assert len(mgr.list_entries()) == 2

    receipt = output / "job-1.receipt.json"
    monkeypatch.setattr(
        mgr_mod,
        "execute_render_job",
        lambda j, **_k: SimpleNamespace(receipt_path=receipt),
    )
    done = mgr.run_next()
    assert done is not None
    assert done.state == "completed"
    assert done.progress_percent == 100.0
    assert done.receipt_path == str(receipt)

    cancelled = mgr.cancel("job-2")
    assert cancelled.state == "cancelled"

    # Simulate stale running state and recover cleanly
    mgr._update_entry("job-2", state="running", error=None)
    assert mgr.recover_interrupted() == 1
    assert mgr.get_entry("job-2").state == "queued"
