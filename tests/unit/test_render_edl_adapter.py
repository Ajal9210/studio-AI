from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem, Transition
from wedding_editor.render.edl_adapter import build_render_job_from_edl
from wedding_editor.render.plan import ResolvedAudioAsset, ResolvedAudioStream, ResolvedMediaAsset
from wedding_editor.render.presets import get_render_preset


def _profile():
    return load_profile_catalog().get("wedding_cinematic")


def _edl(*items: TimelineItem) -> EDL:
    profile = _profile()
    return EDL(
        sequence=EDLSchema(
            sequence_fps_num=profile.fps_num,
            sequence_fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        items=items
        or (
            TimelineItem(
                media_id="media-1",
                src_in_frames=0,
                src_out_frames=100,
                rec_in_frames=0,
                rec_out_frames=100,
                src_fps_num=25,
                src_fps_den=1,
            ),
        ),
    )


def _asset(tmp_path: Path, media_id: str = "media-1", **updates) -> ResolvedMediaAsset:
    values = {
        "media_id": media_id,
        "media_type": "VIDEO",
        "source_path": str(tmp_path / f"{media_id}.mp4"),
        "sha256": "a" * 64,
        "duration_frames": 250,
        "fps_num": 25,
        "fps_den": 1,
        "video_stream_id": "v:0",
    }
    values.update(updates)
    return ResolvedMediaAsset(**values)


def _build(tmp_path: Path, edl: EDL | None = None, index=None, **kwargs):
    return build_render_job_from_edl(
        edl or _edl(),
        profile=kwargs.pop("profile", _profile()),
        preset=kwargs.pop("preset", get_render_preset("h264_delivery")),
        trusted_media_index=index if index is not None else {"media-1": _asset(tmp_path)},
        job_id=kwargs.pop("job_id", "ai-edl-render-01"),
        output_path=kwargs.pop("output_path", str(tmp_path / "output" / "final.mp4")),
        music_asset=kwargs.pop("music_asset", None),
    )


def test_adapts_ai_edl_to_immutable_render_job_without_opening_media(tmp_path: Path):
    report = _build(tmp_path)

    assert report.ready is True
    assert report.blockers == ()
    assert report.job is not None
    assert report.job.plan.profile_id == "wedding_cinematic"
    assert report.job.plan.total_frames == 100
    assert len(report.job.plan.inputs) == 1
    assert report.job.plan.inputs[0].media_id == "media-1"
    assert report.job.plan.inputs[0].source_sha256 == "a" * 64
    assert not (tmp_path / "media-1.mp4").exists()


def test_adapts_multiple_ordered_edl_clips_and_media_assets(tmp_path: Path):
    edl = _edl(
        TimelineItem(
            media_id="media-1",
            src_in_frames=0,
            src_out_frames=50,
            rec_in_frames=0,
            rec_out_frames=50,
            src_fps_num=25,
        ),
        TimelineItem(
            media_id="media-2",
            src_in_frames=20,
            src_out_frames=70,
            rec_in_frames=50,
            rec_out_frames=100,
            src_fps_num=25,
        ),
    )
    report = _build(
        tmp_path,
        edl,
        {"media-1": _asset(tmp_path), "media-2": _asset(tmp_path, "media-2")},
    )

    assert report.ready is True
    assert report.job is not None
    assert [item.media_id for item in report.job.plan.inputs] == ["media-1", "media-2"]
    assert [item.record_in_frames for item in report.job.plan.inputs] == [0, 50]
    assert report.job.plan.total_frames == 100


def test_rejects_non_video_edl_items_instead_of_silently_dropping_them(tmp_path: Path):
    item = TimelineItem(
        kind="TITLE",
        media_id="media-1",
        src_in_frames=0,
        src_out_frames=100,
        rec_in_frames=0,
        rec_out_frames=100,
        src_fps_num=25,
    )
    report = _build(tmp_path, _edl(item))

    assert report.ready is False
    assert "unsupported_edl_item_kind:0:TITLE" in report.blockers


def test_rejects_non_main_edl_tracks(tmp_path: Path):
    item = TimelineItem(
        media_id="media-1",
        src_in_frames=0,
        src_out_frames=100,
        rec_in_frames=0,
        rec_out_frames=100,
        track=2,
        src_fps_num=25,
    )
    report = _build(tmp_path, _edl(item))

    assert report.ready is False
    assert "unsupported_edl_track:0:2" in report.blockers


def test_rejects_speed_changes_and_transitions(tmp_path: Path):
    speed_item = TimelineItem(
        media_id="media-1",
        src_in_frames=0,
        src_out_frames=100,
        rec_in_frames=0,
        rec_out_frames=50,
        speed=2.0,
        src_fps_num=25,
    )
    speed_report = _build(tmp_path, _edl(speed_item))
    assert speed_report.ready is False
    assert "unsupported_edl_speed:0" in speed_report.blockers

    transition_item = TimelineItem(
        media_id="media-1",
        src_in_frames=0,
        src_out_frames=100,
        rec_in_frames=0,
        rec_out_frames=100,
        src_fps_num=25,
        transition_out=Transition(kind="dissolve", duration_frames=10),
    )
    transition_report = _build(tmp_path, _edl(transition_item))
    assert transition_report.ready is False
    assert "unsupported_edl_transition:0:out" in transition_report.blockers


def test_rejects_missing_or_wrong_media_identity(tmp_path: Path):
    missing = _build(tmp_path, index={})
    assert missing.ready is False
    assert "media_id_not_resolved:media-1" in missing.blockers

    wrong = _build(tmp_path, index={"media-1": _asset(tmp_path, "other-media")})
    assert wrong.ready is False
    assert "media_index_identity_mismatch:media-1" in wrong.blockers


def test_rejects_media_type_and_fps_mismatch(tmp_path: Path):
    audio_asset = _asset(tmp_path).model_copy(update={"media_type": "AUDIO"})
    audio = _build(tmp_path, index={"media-1": audio_asset})
    assert audio.ready is False
    assert "media_type_mismatch:media-1" in audio.blockers

    wrong_fps = _build(tmp_path, index={"media-1": _asset(tmp_path, fps_num=30)})
    assert wrong_fps.ready is False
    assert "source_frame_rate_mismatch:0" in wrong_fps.blockers


def test_rejects_sequence_profile_mismatch_and_empty_edl(tmp_path: Path):
    wrong_profile = _profile().model_copy(update={"fps_num": 30})
    mismatch = _build(tmp_path, profile=wrong_profile)
    assert mismatch.ready is False
    assert "edl_sequence_profile_mismatch" in mismatch.blockers

    empty = EDL(sequence=_edl().sequence, items=())
    empty_report = _build(tmp_path, empty)
    assert empty_report.ready is False
    assert "edl_contains_no_items" in empty_report.blockers


def test_rejects_output_path_that_collides_with_source_or_is_invalid(tmp_path: Path):
    collision = _build(tmp_path, output_path=str(tmp_path / "media-1.mp4"))
    assert collision.ready is False
    assert any(item.startswith("render_job_validation_failed:") for item in collision.blockers)

    relative = _build(tmp_path, output_path="relative.mp4")
    assert relative.ready is False
    assert any(item.startswith("render_job_validation_failed:") for item in relative.blockers)


def test_report_is_immutable(tmp_path: Path):
    report = _build(tmp_path)
    assert report.job is not None
    with pytest.raises(ValidationError):
        report.ready = False


def test_adapter_adds_linked_original_audio_and_music_asset(tmp_path: Path):
    video_asset = _asset(
        tmp_path,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=192000,
            ),
        ),
    )
    music_asset = ResolvedAudioAsset(
        media_id="music-1",
        source_path=str(tmp_path / "music.wav"),
        sha256="b" * 64,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=96000,
            ),
        ),
    )
    report = _build(
        tmp_path,
        index={"media-1": video_asset},
        music_asset=music_asset,
    )

    assert report.ready is True
    assert report.job is not None
    plan = report.job.plan
    assert len(plan.audio_assets) == 1
    assert [item.role for item in plan.audio_inputs] == ["ORIGINAL_AUDIO", "MUSIC"]
    assert plan.audio_inputs[0].input_index == 0
    assert plan.audio_inputs[0].source_out_samples == 192000
    assert plan.audio_inputs[1].input_index == 1
    assert plan.audio_inputs[1].source_out_samples == 96000
    assert plan.audio_inputs[1].gain_db == -12.0



def test_adapter_fails_closed_for_nonzero_audio_stream_start_offset(tmp_path: Path):
    video_asset = _asset(
        tmp_path,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0", sample_rate=48000, channels=2,
                duration_samples=192000, start_offset_samples=2400,
            ),
        ),
    )
    report = _build(tmp_path, index={"media-1": video_asset})

    assert report.ready is False
    assert "unsupported_original_audio_start_offset:media-1:a:0" in report.blockers
    assert report.job is None
