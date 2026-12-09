from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from wedding_editor import automation
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy


def test_wedding_profile_writes_twenty_scene_review_plan(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "camera.mp4"
    clip.write_bytes(b"synthetic-wedding-source")
    index = output / "media_index.json"
    record = {
        "id": "wedding-camera-1",
        "relative_path": "camera.mp4",
        "extension": ".mp4",
        "duration_seconds": 8.0,
        "streams": [
            {
                "codec_type": "video", "avg_frame_rate": "25/1",
                "duration": "8.0", "nb_frames": "200",
                "width": 1920, "height": 1080,
            },
            {
                "codec_type": "audio", "sample_rate": "48000",
                "channels": 2, "duration": "8.0",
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

    def fake_analysis(index_path: Path, *, policy: Any, writer: Any, params: Any, limit=None):
        document = ShotsDocument(
            media_id="wedding-camera-1", relative_path="camera.mp4",
            fps_num=25, fps_den=1, duration_frames=200, width=1920, height=1080,
            detector={"name": "test"}, library={"test": "fixture"},
            shots=(
                {"id": "wedding-shot-1", "media_id": "wedding-camera-1",
                 "start_frame": 0, "end_frame": 100, "scene_score": 1.0},
                {"id": "wedding-shot-2", "media_id": "wedding-camera-1",
                 "start_frame": 100, "end_frame": 200, "scene_score": 1.0},
            ),
        )
        writer.write_json("shots.json", {
            "schema": SHOTS_SCHEMA, "media_count": 1,
            "media": [document.model_dump(mode="json", by_alias=True)],
        })
        return {"requested": 1, "completed": 1, "failed": []}

    monkeypatch.setattr(automation, "run_scene_detection", fake_analysis)
    monkeypatch.setattr(
        automation, "run_audio_sync",
        lambda *args, **kwargs: {
            "schema": "ai-editor-sync-report/1", "status": "skipped_by_test",
            "source_policy": "read_only",
        },
    )
    monkeypatch.setattr(
        automation, "score_documents",
        lambda documents, media_paths, **kwargs: {
            "schema": "ai-editor-shot-quality/1", "method": "test",
            "scoring": "fixture", "shot_count": 2, "selected_count": 2,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["wedding-shot-1", "wedding-shot-2"],
            "shots": [
                {"shot_id": shot_id, "sharpness": 0.9, "exposure": 0.9,
                 "contrast": 0.9, "total": 0.9}
                for shot_id in ["wedding-shot-1", "wedding-shot-2"]
            ],
            "source_policy": "read_only",
        },
    )

    report = automation.run_auto_pipeline(
        index, config=config, policy=policy, profile_id="wedding_cinematic"
    )

    workspace = Path(report["premiere_xml"]).parent
    review_path = workspace / "wedding_scene_review.json"
    review = json.loads(review_path.read_text(encoding="utf-8"))
    assert report["project_type"] == "wedding"
    assert report["wedding_scene_review"] == str(review_path)
    assert report["wedding_scene_classification_status"] == "pending_semantic_scene_classifier"
    assert len(review["scenes"]) == 20
    assert review["unassigned_shot_ids"] == ["wedding-shot-1", "wedding-shot-2"]
    assert all(scene["assigned_shot_ids"] == [] for scene in review["scenes"])
    assert review["original_media_modified"] is False
    assert clip.read_bytes() == b"synthetic-wedding-source"
