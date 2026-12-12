"""Unit tests for TimelineV3 RenderJob adapter, V3 pipeline output, and 10-stage DAG."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from wedding_editor import automation
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.cli import app
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.models import Shot
from wedding_editor.core.policy import build_policy
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    ColorLook,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)
from wedding_editor.orchestration import JobState
from wedding_editor.orchestration import runner as orch_runner
from wedding_editor.render.edl_adapter import build_render_job_from_timeline_v3
from wedding_editor.render.filtergraph import compile_main_video_filtergraph
from wedding_editor.render.plan import (
    ResolvedAudioAsset,
    ResolvedAudioStream,
    ResolvedMediaAsset,
)
from wedding_editor.render.presets import get_render_preset


def test_build_render_job_from_timeline_v3_compiles_transitions_look_and_loudnorm(
    tmp_path: Path,
) -> None:
    profile = load_profile_catalog().get("wedding_cinematic")
    preset = get_render_preset("h264_delivery")
    look = ColorLook(look_id="warm", exposure=0.1, contrast=0.05, intensity=0.8)
    timeline = TimelineV3(
        sequence=TimelineSequence(
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        tracks=(
            TimelineTrack(
                track_id="v1",
                media_type="VIDEO",
                role="MAIN_VIDEO",
                index=1,
                name="Main",
            ),
            TimelineTrack(
                track_id="a2",
                media_type="AUDIO",
                role="MUSIC",
                index=1,
                name="Music",
            ),
        ),
        clips=(
            VideoClip(
                clip_id="c1",
                track_id="v1",
                media_id="cam-1",
                source_in_frames=0,
                source_out_frames=100,
                source_duration_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=100,
                color_look=look,
            ),
            VideoClip(
                clip_id="c2",
                track_id="v1",
                media_id="cam-2",
                source_in_frames=0,
                source_out_frames=100,
                source_duration_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=85,
                record_out_frames=185,
                color_look=look,
            ),
            AudioClip(
                clip_id="music-1",
                track_id="a2",
                media_id="bgm",
                source_stream_id="a:0",
                audio_role="MUSIC",
                source_in_samples=0,
                source_out_samples=355200,
                source_duration_samples=480000,
                source_sample_rate=48000,
                record_in_frames=0,
                record_out_frames=185,
                gain_db=-10.0,
            ),
        ),
        transitions=(
            TimelineTransition(
                transition_id="tr-1",
                from_clip_id="c1",
                to_clip_id="c2",
                kind="dissolve",
                duration_frames=15,
            ),
        ),
    )
    assets = {
        mid: ResolvedMediaAsset(
            media_id=mid,
            media_type="VIDEO",
            source_path=str(tmp_path / f"{mid}.mp4"),
            sha256="a" * 64,
            duration_frames=100,
            fps_num=25,
            fps_den=1,
            video_stream_id="v:0",
        )
        for mid in ("cam-1", "cam-2")
    }
    music = ResolvedAudioAsset(
        media_id="bgm",
        source_path=str(tmp_path / "bgm.wav"),
        sha256="b" * 64,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
        ),
    )
    res = build_render_job_from_timeline_v3(
        timeline,
        profile=profile,
        preset=preset,
        trusted_media_index=assets,
        job_id="v3-job-1",
        output_path=tmp_path / "out" / "final_v3.mp4",
        music_asset=music,
        allow_transitions=True,
        target_lufs=-14.0,
    )
    assert res.ready is True
    assert res.job is not None
    assert len(res.job.plan.transitions) == 1
    assert res.job.plan.target_lufs == -14.0
    graph = compile_main_video_filtergraph(res.job.plan, preset)
    assert "xfade=transition=fade:duration=0.600000:offset=3.400000[vout]" in graph.filter_complex
    assert "loudnorm=I=-14.0:TP=-1.0:LRA=11" in graph.filter_complex


def test_auto_pipeline_emits_render_job_v3_with_transitions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    (source / "cam.mp4").write_bytes(b"v3-bytes")
    index = output / "media_index.json"
    index.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(source),
                "files": [
                    {
                        "id": "cam-1",
                        "relative_path": "cam.mp4",
                        "extension": ".mp4",
                        "duration_seconds": 8.0,
                        "streams": [
                            {
                                "codec_type": "video",
                                "avg_frame_rate": "25/1",
                                "duration": "8.0",
                                "nb_frames": "200",
                                "width": 1920,
                                "height": 1080,
                                "time_base": "1/12800",
                                "duration_ts": "102400",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    def fake_analysis(_index: Path, *, writer: Any, **_kwargs: Any) -> dict[str, Any]:
        doc = ShotsDocument(
            media_id="cam-1",
            relative_path="cam.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=200,
            shots=(
                Shot(id="s1", media_id="cam-1", start_frame=0, end_frame=100),
                Shot(id="s2", media_id="cam-1", start_frame=100, end_frame=200),
            ),
        )
        writer.write_json(
            "shots.json",
            {
                "schema": SHOTS_SCHEMA,
                "media_count": 1,
                "media": [doc.model_dump(mode="json", by_alias=True)],
            },
        )
        return {"requested": 1, "completed": 1, "failed": []}

    monkeypatch.setattr(automation, "run_scene_detection", fake_analysis)
    monkeypatch.setattr(
        automation,
        "score_documents",
        lambda *_a, **_k: {
            "schema": "ai-editor-shot-quality/1",
            "method": "synthetic",
            "scoring": "test",
            "shot_count": 2,
            "selected_count": 2,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["s1", "s2"],
            "shots": [
                {"shot_id": "s1", "brightness": 120.0, "sharpness": 0.7, "contrast": 0.5},
                {"shot_id": "s2", "brightness": 125.0, "sharpness": 0.8, "contrast": 0.5},
            ],
            "source_policy": "read_only",
        },
    )
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    report = automation.run_auto_pipeline(
        index, config=config, policy=policy, profile_id="wedding_cinematic"
    )
    assert report["render_job_v3"] is not None
    assert Path(str(report["render_job_v3"])).is_file()
    assert report["sync_drift_detected"] is False


def test_orchestrator_tracks_all_ten_stages_and_cli_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    index = output / "media_index.json"
    index.write_text('{"schema": "wedding-media-index/1"}', encoding="utf-8")
    run_dir = output / "auto-edit-20260101-111111"
    run_dir.mkdir()
    xml_path = run_dir / "premiere_import.xml"
    xml_path.write_text("<xmeml/>", encoding="utf-8")

    seen: dict[str, Any] = {}

    def fake_auto(idx: Path, **kwargs: Any) -> dict[str, Any]:
        seen["idx"] = idx
        seen.update(kwargs)
        return {"premiere_xml": str(xml_path), "sync_status": "synchronized"}

    monkeypatch.setattr(orch_runner, "run_auto_pipeline", fake_auto)
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    _, checkpoint = orch_runner.run_orchestrated_auto(
        index,
        config=config,
        policy=policy,
        profile_id="motion_design",
        subtitle_language="en",
    )
    assert checkpoint.job_state is JobState.COMPLETED
    assert "qc_inspector" in checkpoint.completed_stage_ids
    assert len(checkpoint.completed_stage_ids) == 10
    assert seen["subtitle_language"] == "en"

    cli_res = CliRunner().invoke(app, ["job", "run", "--help"])
    assert cli_res.exit_code == 0
    assert "--lang" in cli_res.stdout
    assert "--preset" in cli_res.stdout
