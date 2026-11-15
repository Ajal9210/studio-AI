import pytest
from pydantic import ValidationError

from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.timeline_v3 import (
    TimelineSequence,
    TimelineTrack,
    TimelineV3,
    VideoClip,
)
from wedding_editor.render.plan import (
    RenderJob,
    ResolvedMediaAsset,
    build_render_preflight,
)
from wedding_editor.render.presets import get_render_preset


def _profile():
    return load_profile_catalog().get("wedding_cinematic")


def _timeline(*, extra_track: bool = False) -> TimelineV3:
    profile = _profile()
    tracks = [
        TimelineTrack(
            track_id="main",
            media_type="VIDEO",
            role="MAIN_VIDEO",
            index=1,
            name="Main",
        )
    ]
    if extra_track:
        tracks.append(
            TimelineTrack(
                track_id="broll",
                media_type="VIDEO",
                role="BROLL",
                index=2,
                name="B-Roll",
            )
        )
    return TimelineV3(
        sequence=TimelineSequence(
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        tracks=tuple(tracks),
        clips=(
            VideoClip(
                clip_id="clip-1",
                track_id="main",
                media_id="media-1",
                source_in_frames=0,
                source_out_frames=100,
                source_duration_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=100,
            ),
        ),
    )


def _asset(**updates) -> ResolvedMediaAsset:
    values = {
        "media_id": "media-1",
        "media_type": "VIDEO",
        "source_path": r"C:\Synthetic\clip.mp4",
        "sha256": "a" * 64,
        "duration_frames": 100,
        "fps_num": 25,
        "fps_den": 1,
        "video_stream_id": "v:0",
    }
    values.update(updates)
    return ResolvedMediaAsset(**values)


def test_preflight_builds_immutable_main_video_hard_cut_plan() -> None:
    report = build_render_preflight(
        _timeline(),
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-1": _asset()},
    )
    assert report.ready is True
    assert report.blockers == ()
    assert report.plan is not None
    assert report.plan.inputs[0].source_path == r"C:\Synthetic\clip.mp4"
    assert report.plan.total_frames == 100
    with pytest.raises(ValidationError):
        report.plan.total_frames = 200


def test_preflight_fails_closed_when_media_is_missing() -> None:
    report = build_render_preflight(
        _timeline(), _profile(), get_render_preset("h264_delivery"), {}
    )
    assert report.ready is False
    assert "media_id_not_resolved:media-1" in report.blockers
    assert report.plan is None


def test_preflight_rejects_enabled_non_main_track() -> None:
    timeline = _timeline(extra_track=True)
    report = build_render_preflight(
        timeline,
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-1": _asset()},
    )
    assert report.ready is False
    assert "unsupported_enabled_track:broll:BROLL" in report.blockers


@pytest.mark.parametrize(
    "path",
    [
        "relative\\clip.mp4",
        r"C:\Synthetic\..\secret.mp4",
        "C:\\Synthetic\\bad|name.mp4",
    ],
)
def test_trusted_asset_rejects_unsafe_or_non_absolute_path(path: str) -> None:
    with pytest.raises(ValidationError):
        _asset(source_path=path)


def test_trusted_asset_rejects_malformed_sha256() -> None:
    with pytest.raises(ValidationError, match="sha256"):
        _asset(sha256="not-a-hash")


def test_preflight_rejects_source_frame_rate_mismatch() -> None:
    report = build_render_preflight(
        _timeline(),
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-1": _asset(fps_num=30)},
    )
    assert report.ready is False
    assert "source_frame_rate_mismatch:clip-1" in report.blockers


def test_render_job_validates_absolute_non_source_output_path() -> None:
    report = build_render_preflight(
        _timeline(),
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-1": _asset()},
    )
    assert report.plan is not None
    job = RenderJob(
        job_id="job-1",
        plan=report.plan,
        output_path=r"E:\Wedding_Editor_Output\final.mp4",
    )
    assert job.output_path.endswith("final.mp4")
    with pytest.raises(ValidationError, match="overwrite a source"):
        RenderJob(
            job_id="job-2",
            plan=report.plan,
            output_path=r"C:\Synthetic\clip.mp4",
        )


def test_preflight_rejects_gap_after_disabled_main_video_clip() -> None:
    timeline = _timeline()
    first = timeline.clips[0]
    disabled_first = first.model_copy(update={"enabled": False})
    second = VideoClip(
        clip_id="clip-2",
        track_id="main",
        media_id="media-2",
        source_in_frames=0,
        source_out_frames=100,
        source_duration_frames=100,
        source_fps_num=25,
        source_fps_den=1,
        record_in_frames=100,
        record_out_frames=200,
    )
    timeline = timeline.model_copy(update={"clips": (disabled_first, second)})
    report = build_render_preflight(
        timeline,
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-2": _asset(media_id="media-2")},
    )
    assert report.ready is False
    assert "main_video_gap_or_overlap:clip-2" in report.blockers


def test_preflight_total_frames_uses_main_video_not_disabled_tail() -> None:
    timeline = _timeline()
    disabled_tail = VideoClip(
        clip_id="disabled-tail",
        track_id="main",
        media_id="media-tail",
        source_in_frames=0,
        source_out_frames=100,
        source_duration_frames=100,
        source_fps_num=25,
        source_fps_den=1,
        record_in_frames=100,
        record_out_frames=200,
        enabled=False,
    )
    timeline = timeline.model_copy(update={"clips": (*timeline.clips, disabled_tail)})
    report = build_render_preflight(
        timeline,
        _profile(),
        get_render_preset("h264_delivery"),
        {"media-1": _asset()},
    )
    assert report.ready is True
    assert report.plan is not None
    assert report.plan.total_frames == 100
