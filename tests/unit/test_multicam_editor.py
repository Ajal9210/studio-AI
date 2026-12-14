from __future__ import annotations

import pytest

from wedding_editor.analysis.multicam_editor import build_ai_multicam_edit_timeline
from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_v3 import AudioClip
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.core.creative_profiles import load_profile_catalog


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
            }
        ],
    }


def _document(media_id: str, camera: str) -> ShotsDocument:
    return ShotsDocument(
        media_id=media_id,
        relative_path=f"{camera}/{media_id}.mp4",
        fps_num=25,
        fps_den=1,
        duration_frames=250,
        width=1920,
        height=1080,
        detector={"name": "synthetic"},
        library={"test": "multicam-editor"},
        shots=(
            {
                "id": f"shot-{media_id}",
                "media_id": media_id,
                "start_frame": 0,
                "end_frame": 250,
                "scene_score": 1.0,
            },
        ),
    )


def test_quality_ranked_cut_maps_later_camera_offset_to_source_frames() -> None:
    records = [_record("a-main", "CAM_A"), _record("b-main", "CAM_B")]
    documents = (
        _document("a-main", "CAM_A"),
        _document("b-main", "CAM_B"),
    )
    sync_report = {
        "status": "synchronized",
        "reference_media_id": "a-main",
        "files": [
            {
                "media_id": "a-main",
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
            {
                "media_id": "b-main",
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 50,
                "rec_out_frames": 300,
                "placement_status": "placed",
            },
        ],
    }
    quality_report = {
        "selected_shot_ids": ["shot-a-main", "shot-b-main"],
        "shots": [
            {"shot_id": "shot-a-main", "total": 0.72},
            {"shot_id": "shot-b-main", "total": 0.91},
        ],
    }

    timeline, report = build_ai_multicam_edit_timeline(
        documents,
        quality_report,
        sync_report,
        records,
        profile=load_profile_catalog().get("wedding_cinematic"),
    )

    assert [clip.media_id for clip in timeline.clips] == ["a-main", "b-main"]
    assert timeline.clips[0].source_in_frames == 0
    assert timeline.clips[0].source_out_frames == 250
    assert timeline.clips[0].record_in_frames == 0
    assert timeline.clips[0].record_out_frames == 250
    assert timeline.clips[1].source_in_frames == 200
    assert timeline.clips[1].source_out_frames == 250
    assert timeline.clips[1].record_in_frames == 250
    assert timeline.clips[1].record_out_frames == 300
    assert report["method"] == "synchronized_visual_quality_heuristic"
    assert report["camera_switch_count"] == 1
    assert report["audio_included"] is False



@pytest.mark.parametrize(
    ("placement_update", "message"),
    [
        ({"src_in_frames": -1}, "bounds"),
        ({"rec_out_frames": 249}, "duration"),
        ({"src_out_frames": 251}, "bounds"),
    ],
)
def test_rejects_invalid_synchronized_placement_geometry(
    placement_update: dict[str, int],
    message: str,
) -> None:
    records = [_record("a-main", "CAM_A"), _record("b-main", "CAM_B")]
    documents = (
        _document("a-main", "CAM_A"),
        _document("b-main", "CAM_B"),
    )
    sync_report = {
        "status": "synchronized",
        "reference_media_id": "a-main",
        "files": [
            {
                "media_id": "a-main",
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
                **placement_update,
            },
            {
                "media_id": "b-main",
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
        ],
    }
    quality_report = {
        "selected_shot_ids": ["shot-a-main", "shot-b-main"],
        "shots": [
            {"shot_id": "shot-a-main", "total": 0.72},
            {"shot_id": "shot-b-main", "total": 0.91},
        ],
    }

    with pytest.raises(MediaError, match=message):
        build_ai_multicam_edit_timeline(
            documents,
            quality_report,
            sync_report,
            records,
            profile=load_profile_catalog().get("wedding_cinematic"),
        )



def test_reference_audio_follows_split_recordings_across_selected_cuts() -> None:
    def audio_record(media_id: str, camera: str, duration_frames: int) -> dict[str, object]:
        duration = duration_frames / 25
        samples = int(duration * 48000)
        return {
            "id": media_id,
            "relative_path": f"{camera}/{media_id}.mp4",
            "extension": ".mp4",
            "duration_seconds": duration,
            "streams": [
                {
                    "codec_type": "video",
                    "avg_frame_rate": "25/1",
                    "duration": str(duration),
                    "nb_frames": str(duration_frames),
                    "width": 1920,
                    "height": 1080,
                },
                {
                    "codec_type": "audio",
                    "sample_rate": "48000",
                    "channels": 2,
                    "duration": str(duration),
                    "duration_ts": str(samples),
                    "time_base": "1/48000",
                    "start_pts": "0",
                    "start_time": "0.0",
                },
            ],
        }

    records = [
        audio_record("a-part1", "CAM_A", 125),
        audio_record("a-part2", "CAM_A", 125),
        audio_record("b-main", "CAM_B", 250),
    ]
    documents = (
        ShotsDocument(
            media_id="a-part1",
            relative_path="CAM_A/a-part1.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=125,
            width=1920,
            height=1080,
            detector={"name": "synthetic"},
            library={"test": "split-audio"},
            shots=({"id": "shot-a1", "media_id": "a-part1", "start_frame": 0, "end_frame": 125},),
        ),
        ShotsDocument(
            media_id="a-part2",
            relative_path="CAM_A/a-part2.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=125,
            width=1920,
            height=1080,
            detector={"name": "synthetic"},
            library={"test": "split-audio"},
            shots=({"id": "shot-a2", "media_id": "a-part2", "start_frame": 0, "end_frame": 125},),
        ),
        ShotsDocument(
            media_id="b-main",
            relative_path="CAM_B/b-main.mp4",
            fps_num=25,
            fps_den=1,
            duration_frames=250,
            width=1920,
            height=1080,
            detector={"name": "synthetic"},
            library={"test": "split-audio"},
            shots=(
                {"id": "shot-b1", "media_id": "b-main", "start_frame": 0, "end_frame": 125},
                {"id": "shot-b2", "media_id": "b-main", "start_frame": 125, "end_frame": 250},
            ),
        ),
    )
    sync_report = {
        "status": "synchronized",
        "reference_media_id": "a-part1",
        "files": [
            {
                "media_id": "a-part1",
                "src_in_frames": 0,
                "src_out_frames": 125,
                "rec_in_frames": 0,
                "rec_out_frames": 125,
                "placement_status": "placed",
            },
            {
                "media_id": "a-part2",
                "src_in_frames": 0,
                "src_out_frames": 125,
                "rec_in_frames": 125,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
            {
                "media_id": "b-main",
                "src_in_frames": 0,
                "src_out_frames": 250,
                "rec_in_frames": 0,
                "rec_out_frames": 250,
                "placement_status": "placed",
            },
        ],
    }
    quality_report = {
        "selected_shot_ids": ["shot-a1", "shot-a2", "shot-b1", "shot-b2"],
        "shots": [
            {"shot_id": "shot-a1", "total": 0.60},
            {"shot_id": "shot-a2", "total": 0.60},
            {"shot_id": "shot-b1", "total": 0.90},
            {"shot_id": "shot-b2", "total": 0.90},
        ],
    }

    timeline, report = build_ai_multicam_edit_timeline(
        documents,
        quality_report,
        sync_report,
        records,
        profile=load_profile_catalog().get("wedding_cinematic"),
    )

    video_clips = [clip for clip in timeline.clips if not isinstance(clip, AudioClip)]
    audio_clips = [clip for clip in timeline.clips if isinstance(clip, AudioClip)]
    assert len(video_clips) == 2
    assert len(audio_clips) == 2
    assert [clip.media_id for clip in audio_clips] == ["a-part1", "a-part2"]
    assert [clip.record_in_frames for clip in audio_clips] == [0, 125]
    assert [clip.record_out_frames for clip in audio_clips] == [125, 250]
    assert report["audio_included"] is True
    assert report["audio_policy"] == "reference_camera_original_audio_linked_per_cut"
    assert report["audio_coverage_ratio"] == 1.0
