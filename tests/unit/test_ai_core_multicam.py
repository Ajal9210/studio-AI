from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree as ET

from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.orchestration import adapters
from wedding_editor.orchestration.contracts import JobRequest, JobState
from wedding_editor.orchestration.facade import run_profile_job


def _video_record(media_id: str, camera: str) -> dict[str, object]:
    return {
        "id": media_id,
        "relative_path": f"{camera}/{media_id}.mp4",
        "extension": ".mp4",
        "duration_seconds": 10.0,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "duration": "10.0",
                "nb_frames": "250",
                "width": 1920,
                "height": 1080,
            },
            {
                "index": 1,
                "codec_type": "audio",
                "codec_name": "aac",
                "sample_rate": "48000",
                "channels": 2,
                "duration": "10.0",
                "time_base": "1/48000",
                "duration_ts": "480000",
                "start_pts": "0",
                "start_time": "0.0",
            },
        ],
    }


def test_ai_core_exports_verified_sync_as_multicamera_premiere_xml(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir()
    output.mkdir()
    records = [
        _video_record("a-main", "CAM_A"),
        _video_record("b-main", "CAM_B"),
    ]
    for record in records:
        (source / str(record["relative_path"])).write_bytes(b"synthetic-source-media")

    index_path = output / "media_index.json"
    index_path.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(source),
                "files": records,
            }
        ),
        encoding="utf-8",
    )

    def fake_scene_detection(
        _index_path: Path,
        *,
        policy,
        writer,
        params,
        limit=None,
    ) -> dict[str, object]:
        documents = []
        for record in records:
            document = ShotsDocument(
                media_id=str(record["id"]),
                relative_path=str(record["relative_path"]),
                fps_num=25,
                fps_den=1,
                duration_frames=250,
                width=1920,
                height=1080,
                detector={"name": "synthetic"},
                library={"test": "ai-core-multicam"},
                shots=(
                    {
                        "id": f"shot-{record['id']}",
                        "media_id": str(record["id"]),
                        "start_frame": 0,
                        "end_frame": 250,
                        "scene_score": 1.0,
                    },
                ),
            )
            documents.append(document.model_dump(mode="json", by_alias=True))
        writer.write_json(
            "shots.json",
            {"schema": SHOTS_SCHEMA, "media_count": len(documents), "media": documents},
        )
        return {"requested": len(documents), "completed": len(documents), "failed": []}

    sync_report = {
        "schema": "studio-ai-multicam-sync/2",
        "status": "synchronized",
        "reference_media_id": "a-main",
        "camera_count": 2,
        "file_count": 2,
        "files": [
            {
                "media_id": "a-main",
                "path": "CAM_A/a-main.mp4",
                "camera": "CAM_A",
                "offset_frames": 0,
                "confidence_db": 12.0,
                "track": 1,
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
            {
                "media_id": "b-main",
                "path": "CAM_B/b-main.mp4",
                "camera": "CAM_B",
                "offset_frames": 0,
                "confidence_db": 11.0,
                "track": 2,
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
        ],
        "source_policy": "read_only",
        "timeline_plan_generated": True,
        "timeline_alignment_applied": False,
    }
    def fake_audio_sync(
        _records,
        *,
        source_root: Path,
        config,
        policy,
        writer,
    ) -> dict[str, object]:
        writer.write_json("sync_report.json", sync_report)
        return sync_report

    monkeypatch.setattr(adapters, "run_scene_detection", fake_scene_detection)
    monkeypatch.setattr(adapters, "run_audio_sync", fake_audio_sync)
    monkeypatch.setattr(
        adapters,
        "score_documents",
        lambda documents, media_paths, **kwargs: {
            "schema": "ai-editor-shot-quality/1",
            "method": "synthetic-test",
            "scoring": "test-fixture",
            "shot_count": 2,
            "selected_count": 2,
            "selection_ratio": 1.0,
            "selected_shot_ids": ["shot-a-main", "shot-b-main"],
            "shots": [
                {
                    "shot_id": "shot-a-main",
                    "media_id": "a-main",
                    "start_frame": 0,
                    "end_frame": 250,
                    "total": 0.72,
                },
                {
                    "shot_id": "shot-b-main",
                    "media_id": "b-main",
                    "start_frame": 0,
                    "end_frame": 250,
                    "total": 0.91,
                },
            ],
            "source_policy": "read_only",
        },
    )

    config = AppConfig(source_roots=(source,), output_root=output)
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    writer = SafeWriter(output)
    request = JobRequest(
        source_root=source,
        output_root=output,
        profile_id="wedding_cinematic",
    )
    result = run_profile_job(
        request,
        config=config,
        index_path=index_path,
        policy=policy,
        writer=writer,
        checkpoint_callback=lambda _checkpoint: None,
    )

    assert result.state is JobState.READY_FOR_REVIEW
    assert result.stage_results[-1].status.value == "completed"
    inspection = json.loads(writer.path("quality_inspection.json").read_text(encoding="utf-8"))
    assert inspection["multicamera_source_timeline_exported"] is True
    assert inspection["ai_edit_cut_applied"] is True
    assert inspection["timeline_mode"] == "ai_multicam_cut_with_source_sequence"
    assert inspection["video_track_count"] == 1
    assert inspection["source_video_track_count"] == 2
    assert inspection["ai_edit_clip_count"] == 1
    assert inspection["ai_edit_audio_track_count"] == 1
    assert inspection["ai_edit_audio_clip_count"] == 1
    assert inspection["ai_edit_audio_included"] is True
    assert inspection["camera_angle_selection_method"] == (
        "synchronized_visual_quality_heuristic"
    )
    editing_stage = next(
        stage for stage in result.stage_results if stage.module_id == "editing_engine"
    )
    assert "edl_v3.json" in editing_stage.output_refs
    assert "source_timeline_v3.json" in editing_stage.output_refs
    assert "media_manifest.json" in editing_stage.output_refs
    assert "camera_cut_decisions.json" in editing_stage.output_refs

    xml_path = writer.path("premiere/StudioAI_AI_Edit_Timeline.xml")
    root = ET.parse(xml_path).getroot()
    assert root.tag == "xmeml"
    video_tracks = root.findall("./sequence/media/video/track")
    assert len(video_tracks) == 1
    assert len(video_tracks[0].findall("clipitem")) == 1
    assert video_tracks[0].findtext("./clipitem/file/name") == "b-main.mp4"
    assert root.findtext("./sequence/duration") == "250"
    audio_tracks = root.findall("./sequence/media/audio/track")
    assert len(audio_tracks) == 1
    audio_clipitems = audio_tracks[0].findall("clipitem")
    assert len(audio_clipitems) == 1
    assert audio_clipitems[0].findtext("./file/name") == "a-main.mp4"
    assert audio_clipitems[0].findtext("./sourcetrack/trackindex") == "1"

    source_xml_path = writer.path("premiere/StudioAI_Multicam_Source_Timeline.xml")
    source_root = ET.parse(source_xml_path).getroot()
    source_video_tracks = source_root.findall("./sequence/media/video/track")
    assert len(source_video_tracks) == 2
    assert len(source_root.findall("./sequence/media/audio/track")) == 1
    assert all(
        path.read_bytes() == b"synthetic-source-media"
        for path in source.rglob("*.mp4")
    )
    assert (output / "sync_report.json").is_file()
    assert inspection["premiere_project_modified"] is False
    assert inspection["source_media_modified"] is False
