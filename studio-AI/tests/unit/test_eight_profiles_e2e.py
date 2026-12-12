"""End-to-end orchestration harness across all eight creative profiles (Phase 7)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from wedding_editor import automation
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.models import Shot
from wedding_editor.core.policy import build_policy
from wedding_editor.orchestration import JobState, StageStatus, run_orchestrated_auto


def _make_e2e_fixture(tmp_path: Path) -> tuple[Path, AppConfig, Any, Path, str]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "camera_a.mp4"
    clip.write_bytes(b"synthetic-e2e-video-stream")
    digest = hashlib.sha256(clip.read_bytes()).hexdigest()
    index = output / "media_index.json"
    record = {
        "id": "synthetic-001",
        "relative_path": "camera_a.mp4",
        "extension": ".mp4",
        "duration_seconds": 4.0,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "duration": "4.0",
                "nb_frames": "100",
                "width": 1920,
                "height": 1080,
                "time_base": "1/12800",
                "duration_ts": "51200",
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
                "time_base": "1/48000",
                "duration_ts": "192000",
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
    return index, config, policy, clip, digest


@pytest.mark.parametrize(
    "profile_id",
    [
        "wedding_cinematic",
        "event_documentary",
        "commercial_brand",
        "product_showcase",
        "social_reels",
        "automotive_dynamic",
        "motion_design",
        "custom_flexible",
    ],
)
def test_all_eight_profiles_run_end_to_end_through_orchestrator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, profile_id: str
) -> None:
    index, config, policy, clip, digest_before = _make_e2e_fixture(tmp_path)
    profile = load_profile_catalog().get(profile_id)

    def fake_analysis(_index: Path, *, writer: Any, **_kwargs: Any) -> dict[str, Any]:
        document = ShotsDocument(
            media_id="synthetic-001",
            relative_path="camera_a.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=100,
            shots=(
                Shot(id="shot-001", media_id="synthetic-001", start_frame=0, end_frame=100),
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
        lambda *_a, **_k: {
            "schema": "ai-editor-shot-quality/1",
            "method": "synthetic-e2e",
            "scoring": "test-fixture",
            "shot_count": 1,
            "selected_count": 1,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["shot-001"],
            "shots": [
                {"shot_id": "shot-001", "brightness": 128.0, "sharpness": 0.7, "contrast": 0.5}
            ],
            "source_policy": "read_only",
        },
    )

    report, checkpoint = run_orchestrated_auto(
        index,
        config=config,
        policy=policy,
        profile_id=profile_id,
    )
    run_dir = Path(report["premiere_xml"]).parent
    assert checkpoint.job_state is JobState.COMPLETED
    assert report["creative_profile"]["id"] == profile_id
    assert report["delivery_allowed"] is True
    assert report["qc_status"] in {"passed", "passed_with_warnings"}

    sync_stage = next(r for r in checkpoint.stage_results if r.module_id == "audio_sync")
    if "camera_sync" in profile.analysis_modules:
        assert sync_stage.status is StageStatus.COMPLETED
    else:
        assert sync_stage.status is StageStatus.SKIPPED

    for artifact in (
        "scene_index.json",
        "audio_plan.json",
        "text_plan.json",
        "motion_plan.json",
        "qc_report.json",
        "orchestration_checkpoint.json",
        "premiere_import.xml",
    ):
        assert (run_dir / artifact).is_file()

    assert hashlib.sha256(clip.read_bytes()).hexdigest() == digest_before
