from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from wedding_editor import automation
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.orchestration import (
    JobState,
    build_desktop_pipeline_plan,
    run_desktop_pipeline_job,
)


def _fixture(tmp_path: Path) -> tuple[Path, AppConfig, Any, str]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "camera_a.mp4"
    clip.write_bytes(b"synthetic-source-placeholder")
    digest = hashlib.sha256(clip.read_bytes()).hexdigest()
    index = output / "media_index.json"
    record = {
        "id": "synthetic-001",
        "relative_path": "camera_a.mp4",
        "extension": ".mp4",
        "duration_seconds": 2.0,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "duration": "2.0",
                "nb_frames": "50",
                "width": 1920,
                "height": 1080,
                "time_base": "1/12800",
                "duration_ts": "25600",
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
                "time_base": "1/48000",
                "duration_ts": "96000",
                "start_pts": "0",
                "start_time": "0.0",
            },
        ],
    }
    index.write_text(
        json.dumps(
            {"schema": "wedding-media-index/1", "source_root": str(source), "files": [record]}
        ),
        encoding="utf-8",
    )
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    return index, config, policy, digest


def test_auto_pipeline_builds_premiere_package_without_writing_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index, config, policy, before = _fixture(tmp_path)
    source_root = index.parent.parent / "source"
    music = source_root / "background.wav"
    music.write_bytes(b"synthetic-music-placeholder")
    index_payload = json.loads(index.read_text(encoding="utf-8"))
    index_payload["files"].append(
        {
            "id": "music-001",
            "relative_path": "background.wav",
            "extension": ".wav",
            "duration_seconds": 4.0,
            "streams": [
                {"codec_type": "audio", "sample_rate": "48000", "channels": 2, "duration": "4.0"}
            ],
        }
    )
    index.write_text(json.dumps(index_payload), encoding="utf-8")

    def fake_analysis(
        index_path: Path,
        *,
        policy: Any,
        writer: Any,
        params: Any,
        limit: int | None = None,
    ) -> dict[str, Any]:
        document = ShotsDocument(
            media_id="synthetic-001",
            relative_path="camera_a.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=50,
            width=1920,
            height=1080,
            detector={"name": "synthetic"},
            library={"test": "fixture"},
            shots=(
                {
                    "id": "shot-001",
                    "media_id": "synthetic-001",
                    "start_frame": 0,
                    "end_frame": 10,
                    "scene_score": 1.0,
                },
                {
                    "id": "shot-002",
                    "media_id": "synthetic-001",
                    "start_frame": 10,
                    "end_frame": 50,
                    "scene_score": 1.0,
                },
            ),
        )
        writer.write_json(
            "shots.json",
            {
                "schema": SHOTS_SCHEMA,
                "media_count": 1,
                "media": [document.model_dump(mode="json", by_alias=True)],
            },
        )
        return {"requested": 1, "completed": 1, "failed": []}

    monkeypatch.setattr(automation, "run_scene_detection", fake_analysis)
    monkeypatch.setattr(
        automation,
        "score_documents",
        lambda documents, media_paths, **kwargs: {
            "schema": "ai-editor-shot-quality/1",
            "method": "synthetic-test",
            "scoring": "test-fixture",
            "shot_count": 2,
            "selected_count": 2,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["shot-001", "shot-002"],
            "shots": [
                {
                    "shot_id": "shot-001",
                    "sharpness": 0.9,
                    "exposure": 0.9,
                    "contrast": 0.9,
                    "total": 0.9,
                },
                {
                    "shot_id": "shot-002",
                    "sharpness": 0.9,
                    "exposure": 0.9,
                    "contrast": 0.9,
                    "total": 0.9,
                },
            ],
            "source_policy": "read_only",
        },
    )
    report = automation.run_auto_pipeline(
        index,
        config=config,
        policy=policy,
        profile_id="social_reels",
        render_preset_id="h264_delivery",
    )

    output_dir = Path(report["premiere_xml"]).parent
    assert report["status"] == "ready_for_premiere_import"
    assert report["source_files"] == 1
    assert report["timeline_items"] == 1
    assert report["project_type"] == "social"
    assert report["creative_profile"]["id"] == "social_reels"
    assert report["sequence"]["sequence_fps_num"] == 30
    assert report["sequence"]["width"] == 1080
    assert report["sequence"]["height"] == 1920
    assert "sequence_format" in report["profile_settings_applied"]
    assert "shot_pacing" in report["profile_settings_applied"]
    assert "shot_pacing" not in report["profile_settings_pending"]
    assert report["profile_pacing"]["excluded_short_shots"] == 1
    assert report["premiere_project_modified"] is False
    assert report["cloud_transfer"] is False
    assert (output_dir / "edl.json").is_file()
    assert (output_dir / "auto_report.json").is_file()
    assert (output_dir / "sync_report.json").is_file()
    assert (output_dir / "quality_report.json").is_file()
    assert (output_dir / "edit_decisions.json").is_file()
    assert (output_dir / "render_job.json").is_file()
    assert (output_dir / "render_job_report.json").is_file()
    render_job = json.loads((output_dir / "render_job.json").read_text(encoding="utf-8"))
    render_report = json.loads((output_dir / "render_job_report.json").read_text(encoding="utf-8"))
    assert render_job["plan"]["profile_id"] == "social_reels"
    assert render_job["plan"]["preset_id"] == "h264_delivery"
    assert len(render_job["plan"]["inputs"]) == 1
    assert render_job["plan"]["inputs"][0]["source_sha256"] == before
    assert render_job["output_path"].endswith("final.mp4")
    assert render_report["status"] == "ready"
    assert render_report["execution"] == "not_started"
    assert render_report["audio_status"] == "mixed_original_audio_and_music"
    assert len(render_job["plan"]["audio_inputs"]) == 2
    assert len(render_job["plan"]["audio_assets"]) == 1
    assert report["render_job"]["ready"] is True
    assert report["render_audio_included"] is True
    assert report["render_music_included"] is True
    assert report["selected_shots"] == 1
    assert report["sync_status"] == "skipped_by_profile"
    assert report["analysis_modules_selected"] == ["quality_scoring", "scene_detection"]
    assert report["analysis_modules_skipped"] == ["camera_sync"]
    assert report["music_included"] is True
    assert report["original_audio_included"] is True
    assert report["original_audio_track_count"] == 1
    assert report["music_source"] == str(music)
    assert report["automatic_timeline_alignment"] is False
    xml = (output_dir / "premiere_import.xml").read_text(encoding="utf-8")
    assert "<xmeml" in xml
    xml_root = ET.fromstring(xml)
    audio_tracks = xml_root.findall("./sequence/media/audio/track")
    assert len(audio_tracks) == 2
    assert audio_tracks[0].findtext("./clipitem/name") == "camera_a.mp4"
    assert audio_tracks[0].findtext("./clipitem/end") == "60"
    assert audio_tracks[1].findtext("./clipitem/name") == "background.wav"
    assert audio_tracks[1].findtext("./clipitem/end") == "60"
    source = index.parent.parent / "source" / "camera_a.mp4"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before



def test_ai_core_runs_real_desktop_pipeline_and_resumes_after_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    index, config, policy, before = _fixture(tmp_path)
    source_root = index.parent.parent / "source"

    def fake_analysis(
        index_path: Path,
        *,
        policy: Any,
        writer: Any,
        params: Any,
        limit: int | None = None,
    ) -> dict[str, Any]:
        document = ShotsDocument(
            media_id="synthetic-001",
            relative_path="camera_a.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=50,
            width=1920,
            height=1080,
            detector={"name": "synthetic"},
            library={"test": "fixture"},
            shots=(
                {
                    "id": "shot-001",
                    "media_id": "synthetic-001",
                    "start_frame": 0,
                    "end_frame": 50,
                    "scene_score": 1.0,
                },
            ),
        )
        writer.write_json(
            "shots.json",
            {
                "schema": SHOTS_SCHEMA,
                "media_count": 1,
                "media": [document.model_dump(mode="json", by_alias=True)],
            },
        )
        return {"requested": 1, "completed": 1, "failed": []}

    monkeypatch.setattr(automation, "run_scene_detection", fake_analysis)
    monkeypatch.setattr(
        automation,
        "score_documents",
        lambda documents, media_paths, **kwargs: {
            "schema": "ai-editor-shot-quality/1",
            "method": "synthetic-test",
            "scoring": "test-fixture",
            "shot_count": 1,
            "selected_count": 1,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["shot-001"],
            "shots": [
                {
                    "shot_id": "shot-001",
                    "sharpness": 0.9,
                    "exposure": 0.9,
                    "contrast": 0.9,
                    "total": 0.9,
                },
            ],
            "source_policy": "read_only",
        },
    )

    plan = build_desktop_pipeline_plan(
        index,
        config=config,
        policy=policy,
        profile_id="social_reels",
    )
    waiting = run_desktop_pipeline_job(plan, approval_granted=lambda _checkpoint: False)

    workspace = policy.output_root / "jobs" / str(plan.request.job_id)
    assert waiting.job_state is JobState.WAITING_FOR_USER
    assert (workspace / "auto_report.json").is_file()
    assert (workspace / "premiere_import.xml").is_file()
    assert (workspace / "review_summary.json").is_file()
    assert (workspace / "edit_decisions.json").is_file()
    assert not (workspace / "export_preparation.json").exists()

    completed = run_desktop_pipeline_job(
        plan,
        approval_granted=lambda _checkpoint: True,
        resume_from=waiting,
    )

    assert completed.job_state is JobState.COMPLETED
    assert completed.completed_stage_ids == plan.requested_module_ids
    assert (workspace / "export_preparation.json").is_file()
    export_prep = json.loads(
        (workspace / "export_preparation.json").read_text(encoding="utf-8")
    )
    assert export_prep["review_approved"] is True
    assert export_prep["render_execution"] == "not_started"
    assert export_prep["premiere_launch"] == "not_started"
    assert export_prep["source_media_modified"] is False
    assert hashlib.sha256((source_root / "camera_a.mp4").read_bytes()).hexdigest() == before

def test_auto_pipeline_rejects_index_outside_approved_roots(tmp_path: Path) -> None:
    index, config, policy, _ = _fixture(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text(index.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(Exception, match="tasdiqlangan"):
        automation.run_auto_pipeline(outside, config=config, policy=policy)
