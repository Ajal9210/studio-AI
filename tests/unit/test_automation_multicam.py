from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from wedding_editor.automation import (
    _multicam_project_from_sync_report,
    export_project_timeline,
)
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.core.timeline_models import TrackKind


def _record(media_id: str, camera: str) -> dict[str, object]:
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
                "codec_type": "audio",
                "sample_rate": "48000",
                "channels": 2,
                "duration": "10.0",
            },
        ],
    }


def _sync_report() -> dict[str, object]:
    return {
        "schema": "studio-ai-multicam-sync/2",
        "status": "synchronized",
        "reference_media_id": "a-main",
        "files": [
            {
                "media_id": "a-main",
                "path": "CAM_A/a-main.mp4",
                "camera": "CAM_A",
                "offset_frames": 0,
                "confidence_db": 8.0,
                "track": 1,
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
            {
                "media_id": "a-split",
                "path": "CAM_A/a-split.mp4",
                "camera": "CAM_A",
                "offset_frames": 250,
                "confidence_db": 12.0,
                "track": 1,
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 250,
                "rec_out_frames": 500,
                "placement_status": "placed",
            },
            {
                "media_id": "b-main",
                "path": "CAM_B/b-main.mp4",
                "camera": "CAM_B",
                "offset_frames": 0,
                "confidence_db": 10.0,
                "track": 2,
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
        ],
    }


def test_sync_report_becomes_editable_multitrack_project() -> None:
    records = [_record("a-main", "CAM_A"), _record("a-split", "CAM_A"), _record("b-main", "CAM_B")]
    project = _multicam_project_from_sync_report(
        records,
        _sync_report(),
        config=AppConfig(),
        profile_id="wedding_cinematic",
        project_name="Synthetic Multicam",
    )

    assert len(project.media) == 3
    assert len(project.clips) == 3
    assert sum(track.kind == TrackKind.VIDEO for track in project.tracks) == 1
    assert sum(track.kind == TrackKind.VIDEO_OVERLAY for track in project.tracks) == 2
    assert sum(track.kind == TrackKind.AUDIO_SOURCE for track in project.tracks) == 1
    main_clip = next(clip for clip in project.clips if clip.clip_id == "multicam-a-main")
    assert main_clip.timeline_start_frame == 0
    assert main_clip.audio is not None
    assert main_clip.audio.sample_end == 480000


def test_sync_report_exports_v3_premiere_xml_without_touching_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir()
    output.mkdir()
    records = [_record("a-main", "CAM_A"), _record("a-split", "CAM_A"), _record("b-main", "CAM_B")]
    for record in records:
        path = source / str(record["relative_path"])
        path.write_bytes(b"synthetic-video-source")
    policy = build_policy(sources=(source,), output_root=output)
    project = _multicam_project_from_sync_report(
        records,
        _sync_report(),
        config=AppConfig(),
        profile_id="wedding_cinematic",
        project_name="Synthetic Multicam",
    )

    report = export_project_timeline(
        project,
        source_root=source,
        policy=policy,
        include_fcp7_xml=True,
    )

    assert report["status"] == "validated_edl_v3"
    assert report["xml_export_status"] == "written"
    xml_path = Path(str(report["fcp7_xml"]))
    root = ET.parse(xml_path).getroot()
    assert root.tag == "xmeml"
    assert root.find(".//sequence/media/video/track") is not None
    assert len(list(source.rglob("*.mp4"))) == 3
    assert len(list(output.iterdir())) == 1
