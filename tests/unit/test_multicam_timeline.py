from __future__ import annotations

import pytest

from wedding_editor.analysis.multicam_timeline import (
    SyncAnchor,
    build_multicam_timeline_plan,
)
from wedding_editor.core.models import MediaFile


def _media(
    media_id: str,
    camera: str,
    *,
    fps_num: int = 25,
    fps_den: int = 1,
    duration: int = 250,
) -> MediaFile:
    return MediaFile(
        id=media_id,
        path=f"{camera}/{media_id}.mp4",
        camera=camera,
        fps_num=fps_num,
        fps_den=fps_den,
        width=1920,
        height=1080,
        duration_frames=duration,
    )


def test_places_each_split_recording_from_its_own_absolute_anchor() -> None:
    media = [
        _media("a1", "CAM_A"),
        _media("a2", "CAM_A"),
        _media("b1", "CAM_B"),
    ]
    anchors = [
        SyncAnchor("a1", 0, 20.0),
        SyncAnchor("a2", 400, 18.0),
        SyncAnchor("b1", 25, 16.0),
    ]

    plan = build_multicam_timeline_plan(
        media, anchors, sequence_fps_num=25, min_confidence_db=8.0
    )

    assert [(p.media_id, p.track, p.rec_in_frames) for p in plan.placements] == [
        ("a1", 1, 0),
        ("a2", 1, 400),
        ("b1", 2, 25),
    ]
    assert plan.review_required is False


def test_converts_variable_source_fps_to_sequence_frames() -> None:
    media = [_media("ntsc", "CAM_A", fps_num=30000, fps_den=1001, duration=300)]
    plan = build_multicam_timeline_plan(
        media, [SyncAnchor("ntsc", 100, 20.0)], sequence_fps_num=25
    )
    placement = plan.placements[0]
    assert placement.rec_in_frames == 100
    assert placement.rec_out_frames == 350


def test_negative_offset_trims_source_before_sequence_zero() -> None:
    media = [_media("early", "CAM_A", duration=250)]
    plan = build_multicam_timeline_plan(
        media, [SyncAnchor("early", -50, 20.0)], sequence_fps_num=25
    )
    placement = plan.placements[0]
    assert placement.src_in_frames == 50
    assert placement.rec_in_frames == 0
    assert placement.rec_out_frames == 200


def test_requires_independent_anchor_for_every_split_file() -> None:
    media = [_media("part1", "CAM_A"), _media("part2", "CAM_A")]
    with pytest.raises(ValueError, match="Every media file"):
        build_multicam_timeline_plan(
            media, [SyncAnchor("part1", 0, 20.0)], sequence_fps_num=25
        )


def test_rejects_low_confidence_alignment_instead_of_guessing() -> None:
    media = [_media("uncertain", "CAM_A")]
    with pytest.raises(ValueError, match="not approved"):
        build_multicam_timeline_plan(
            media,
            [SyncAnchor("uncertain", 0, 3.0, status="review_required")],
            sequence_fps_num=25,
        )


def test_rejects_anchor_for_unknown_media() -> None:
    with pytest.raises(ValueError, match="unknown media"):
        build_multicam_timeline_plan(
            [_media("known", "CAM_A")],
            [SyncAnchor("unknown", 0, 20.0)],
            sequence_fps_num=25,
        )

def test_rejects_non_finite_sync_confidence() -> None:
    media = [_media("bad-confidence", "CAM_A")]
    with pytest.raises(ValueError, match="must be finite"):
        build_multicam_timeline_plan(
            media,
            [SyncAnchor("bad-confidence", 0, float("nan"))],
            sequence_fps_num=25,
        )


def test_rejects_boolean_offset_as_not_a_frame_count() -> None:
    media = [_media("bad-offset", "CAM_A")]
    with pytest.raises(ValueError, match="integer frame count"):
        build_multicam_timeline_plan(
            media,
            [SyncAnchor("bad-offset", True, 20.0)],
            sequence_fps_num=25,
        )

def test_overlapping_files_from_same_camera_use_separate_tracks() -> None:
    media = [
        _media("part1", "CAM_A", duration=250),
        _media("part2", "CAM_A", duration=250),
        _media("cam_b", "CAM_B", duration=250),
    ]
    anchors = [
        SyncAnchor("part1", 0, 20.0),
        SyncAnchor("part2", 100, 20.0),
        SyncAnchor("cam_b", 0, 20.0),
    ]
    plan = build_multicam_timeline_plan(media, anchors, sequence_fps_num=25)
    tracks = {p.media_id: p.track for p in plan.placements}
    assert tracks["part1"] != tracks["part2"]
    assert tracks["cam_b"] not in {tracks["part1"], tracks["part2"]}


def test_non_overlapping_split_files_reuse_camera_track() -> None:
    media = [
        _media("part1", "CAM_A", duration=100),
        _media("part2", "CAM_A", duration=100),
    ]
    anchors = [SyncAnchor("part1", 0, 20.0), SyncAnchor("part2", 100, 20.0)]
    plan = build_multicam_timeline_plan(media, anchors, sequence_fps_num=25)
    assert len({p.track for p in plan.placements}) == 1


def test_sub_frame_offset_is_retained_until_timeline_frame_conversion() -> None:
    media = [_media("precise", "CAM_A")]
    plan = build_multicam_timeline_plan(
        media,
        [SyncAnchor("precise", 18, 20.0, offset_seconds=0.725)],
        sequence_fps_num=25,
    )
    placement = plan.placements[0]
    assert placement.sync_offset_frames == 18
    assert placement.sync_offset_seconds == pytest.approx(0.725)
    assert placement.rec_in_frames == 18


def test_negative_sub_frame_offset_trims_source_using_precise_seconds() -> None:
    media = [_media("early-precise", "CAM_A")]
    plan = build_multicam_timeline_plan(
        media,
        [SyncAnchor("early-precise", -18, 20.0, offset_seconds=-0.725)],
        sequence_fps_num=25,
    )
    placement = plan.placements[0]
    assert placement.sync_offset_seconds == pytest.approx(-0.725)
    assert placement.sync_offset_frames == -18
    assert placement.src_in_frames == 19
    assert placement.rec_in_frames == 0
