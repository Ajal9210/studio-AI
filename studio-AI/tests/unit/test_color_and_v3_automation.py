"""Tests for ColorLook FFmpeg filters, V3 transition export, subtitles & render CLI."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest
from typer.testing import CliRunner

from wedding_editor import automation
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.cli import app
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.models import EDL, EDLSchema, Shot, TimelineItem
from wedding_editor.core.policy import build_policy
from wedding_editor.core.timeline_v3 import ColorLook
from wedding_editor.render.edl_adapter import build_render_job_from_edl
from wedding_editor.render.filtergraph import (
    build_color_look_filter,
    compile_main_video_filtergraph,
)
from wedding_editor.render.plan import ResolvedMediaAsset
from wedding_editor.render.presets import get_render_preset


def test_color_look_filter_compiles_into_main_video_filtergraph(tmp_path: Path) -> None:
    look = ColorLook(
        look_id="warm_cinematic",
        exposure=0.1,
        contrast=0.08,
        saturation=1.05,
        temperature=8.0,
        intensity=0.7,
    )
    compiled_look = build_color_look_filter(look)
    assert compiled_look is not None
    assert "eq=" in compiled_look
    assert "colorbalance=" in compiled_look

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
                media_id="cam-a",
                src_in_frames=0,
                src_out_frames=75,
                rec_in_frames=0,
                rec_out_frames=75,
                src_fps_num=profile.fps_num,
                src_fps_den=profile.fps_den,
            ),
        ),
    )
    asset = ResolvedMediaAsset(
        media_id="cam-a",
        media_type="VIDEO",
        source_path=str(tmp_path / "cam-a.mp4"),
        sha256="a" * 64,
        duration_frames=100,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
        video_stream_id="v:0",
    )
    report = build_render_job_from_edl(
        edl,
        profile=profile,
        preset=preset,
        trusted_media_index={"cam-a": asset},
        job_id="look-job-01",
        output_path=str(tmp_path / "output" / "final.mp4"),
        apply_profile_color_look=True,
    )
    assert report.ready is True
    assert report.job is not None
    assert report.job.plan.inputs[0].color_look is not None
    graph = compile_main_video_filtergraph(report.job.plan, preset)
    assert "colorbalance=" in graph.filter_complex


def test_auto_pipeline_exports_v3_transitions_and_multilingual_subtitles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "camera_a.mp4"
    clip.write_bytes(b"synthetic-v3-video")
    digest_before = hashlib.sha256(clip.read_bytes()).hexdigest()

    transcript = source / "transcript.json"
    transcript.write_text(
        json.dumps(
            {
                "cues": [
                    {
                        "cue_id": "uz-1",
                        "language": "uz",
                        "start_ms": 0,
                        "end_ms": 1800,
                        "text": "Kelin-kuyovning baxtli lahzalari.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    index = output / "media_index.json"
    index.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(source),
                "files": [
                    {
                        "id": "cam-001",
                        "relative_path": "camera_a.mp4",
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
            media_id="cam-001",
            relative_path="camera_a.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=200,
            shots=(
                Shot(id="shot-001", media_id="cam-001", start_frame=0, end_frame=100),
                Shot(id="shot-002", media_id="cam-001", start_frame=100, end_frame=200),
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
            "method": "synthetic-test",
            "scoring": "test-fixture",
            "shot_count": 2,
            "selected_count": 2,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["shot-001", "shot-002"],
            "shots": [
                {"shot_id": "shot-001", "brightness": 130.0, "sharpness": 0.7, "contrast": 0.5},
                {"shot_id": "shot-002", "brightness": 135.0, "sharpness": 0.75, "contrast": 0.55},
            ],
            "source_policy": "read_only",
        },
    )

    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    report = automation.run_auto_pipeline(
        index,
        config=config,
        policy=policy,
        profile_id="wedding_cinematic",
        subtitle_language="uz",
    )
    assert "color_look" in report["profile_settings_applied"]
    assert "transition_effects" in report["profile_settings_applied"]
    assert report["edl_v3_json"] and Path(report["edl_v3_json"]).is_file()
    assert report["premiere_v3_xml"] and Path(report["premiere_v3_xml"]).is_file()
    assert report["subtitles_srt"] and Path(report["subtitles_srt"]).is_file()
    assert report["subtitles_vtt"] and Path(report["subtitles_vtt"]).is_file()

    v3_xml_root = ET.fromstring(Path(report["premiere_v3_xml"]).read_text(encoding="utf-8"))
    assert len(v3_xml_root.findall("./sequence/media/video/track/transitionitem")) == 1
    assert hashlib.sha256(clip.read_bytes()).hexdigest() == digest_before


def test_cli_registers_render_run_command() -> None:
    runner = CliRunner()
    res = runner.invoke(app, ["render", "--help"])
    assert res.exit_code == 0
    assert "run" in res.stdout
