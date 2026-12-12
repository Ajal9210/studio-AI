from __future__ import annotations

import pytest
from pydantic import ValidationError

from wedding_editor.core.timeline_models import (
    AudioPlacement,
    AudioStream,
    ClipKind,
    MediaAsset,
    ParameterValue,
    SequenceSettings,
    TimelineClip,
    TimelineProject,
    TimelineTrack,
    TimelineTransition,
    TrackKind,
    TransitionKind,
)


def _project() -> TimelineProject:
    media = MediaAsset(
        media_id="camera-a", media_type="video", media_ref="media/camera-a.mp4",
        duration_frames=250, fps_num=25, fps_den=1,
        audio_streams=(AudioStream(stream_id="audio-1", sample_rate=48000, channels=2),),
    )
    tracks = (
        TimelineTrack(track_id="v1", name="Main video", kind=TrackKind.VIDEO, order=0),
        TimelineTrack(track_id="v2", name="B-roll", kind=TrackKind.VIDEO_OVERLAY, order=1),
        TimelineTrack(track_id="a1", name="Camera audio", kind=TrackKind.AUDIO_SOURCE, order=2),
        TimelineTrack(track_id="s1", name="Subtitles", kind=TrackKind.SUBTITLE, order=3),
    )
    clips = (
        TimelineClip(
            clip_id="clip-1", track_id="v1", kind=ClipKind.VIDEO,
            timeline_start_frame=0, timeline_end_frame=100,
            media_id="camera-a", source_in_frame=0, source_out_frame=100,
            source_fps_num=25, source_fps_den=1,
            audio=AudioPlacement(
                stream_id="audio-1", sample_rate=48000,
                sample_start=0, sample_end=192000, source_audio_policy="retain",
            ),
        ),
        TimelineClip(
            clip_id="clip-2", track_id="v1", kind=ClipKind.VIDEO,
            timeline_start_frame=101, timeline_end_frame=151,
            media_id="camera-a", source_in_frame=100, source_out_frame=150,
            source_fps_num=25, source_fps_den=1,
        ),
    )
    return TimelineProject(
        project_id="project-1", name="Synthetic project",
        sequence=SequenceSettings(duration_frames=200),
        tracks=tracks, media=(media,), clips=clips,
    )


def test_supports_multiple_video_tracks_and_overlapping_broll() -> None:
    project = _project()
    assert len(project.tracks) == 4
    assert project.clips[0].timeline_start_frame < project.clips[1].timeline_end_frame
    assert project.clips[0].audio is not None
    assert project.clips[0].audio.source_audio_policy == "retain"


def test_audio_samples_have_explicit_sample_rate_and_integer_positions() -> None:
    placement = AudioPlacement(
        sample_rate=48000, sample_start=480, sample_end=960, source_audio_policy="mute",
    )
    assert placement.sample_rate == 48000
    assert placement.sample_start == 480
    assert placement.source_audio_policy == "mute"


def test_rejects_negative_timeline_positions() -> None:
    with pytest.raises(ValidationError):
        TimelineClip(
            clip_id="x", track_id="v1", kind=ClipKind.VIDEO,
            timeline_start_frame=-1, timeline_end_frame=10,
            media_id="m", source_in_frame=0, source_out_frame=10,
            source_fps_num=25, source_fps_den=1,
        )


def test_rejects_unknown_fields_and_is_immutable() -> None:
    project = _project()
    with pytest.raises(ValidationError):
        TimelineProject(
            project_id="p", name="n", sequence=SequenceSettings(),
            tracks=(), unexpected="no",
        )
    with pytest.raises(ValidationError):
        project.name = "changed"  # type: ignore[misc]


def test_rejects_missing_media_reference() -> None:
    project = _project().model_dump()
    project["clips"][0]["media_id"] = "missing"
    with pytest.raises(ValidationError, match="media not found"):
        TimelineProject.model_validate(project)


def test_rejects_incompatible_track_kind() -> None:
    project = _project().model_dump()
    project["tracks"][0]["kind"] = "audio_source"
    with pytest.raises(ValidationError, match="clip kind incompatible"):
        TimelineProject.model_validate(project)


def test_rejects_source_range_outside_media_duration() -> None:
    project = _project().model_dump()
    project["clips"][0]["source_out_frame"] = 251
    with pytest.raises(ValidationError, match="exceeds media duration"):
        TimelineProject.model_validate(project)


def test_rejects_non_adjacent_transition() -> None:
    project = _project().model_dump()
    project["transitions"] = [{
        "transition_id": "t1", "from_clip_id": "clip-1",
        "to_clip_id": "clip-2", "kind": TransitionKind.DISSOLVE.value,
        "duration_frames": 10,
        "outgoing_handle_frames": 10,
        "incoming_handle_frames": 10,
    }]
    with pytest.raises(ValidationError, match="must be adjacent"):
        TimelineProject.model_validate(project)


def test_rejects_duplicate_track_ids() -> None:
    project = _project().model_dump()
    project["tracks"] = [project["tracks"][0], project["tracks"][0]]
    with pytest.raises(ValidationError, match="duplicate track_id"):
        TimelineProject.model_validate(project)


def test_transition_cut_must_have_zero_duration() -> None:
    with pytest.raises(ValidationError, match="cut transition duration"):
        TimelineTransition(
            transition_id="t", from_clip_id="a", to_clip_id="b",
            kind=TransitionKind.CUT, duration_frames=1,
        )


def test_generator_graphic_requires_payload() -> None:
    with pytest.raises(ValidationError, match="generator_payload"):
        TimelineClip(
            clip_id="g", track_id="g1", kind=ClipKind.GRAPHIC,
            timeline_start_frame=0, timeline_end_frame=20,
        )


def test_nested_parameters_are_immutable_and_finite() -> None:
    parameter = ParameterValue(key="exposure", value=0.25)
    with pytest.raises(ValidationError):
        parameter.value = 0.5  # type: ignore[misc]
    with pytest.raises(ValidationError, match="finite"):
        ParameterValue(key="gain", value=float("inf"))


def test_transition_requires_source_handles() -> None:
    project = _project().model_dump()
    project["clips"][1]["track_id"] = "v1"
    project["clips"][1]["timeline_start_frame"] = 100
    project["clips"][1]["timeline_end_frame"] = 150
    project["transitions"] = [{
        "transition_id": "t1", "from_clip_id": "clip-1",
        "to_clip_id": "clip-2", "kind": TransitionKind.DISSOLVE.value,
        "duration_frames": 10,
        "outgoing_handle_frames": 10, "incoming_handle_frames": 10,
    }]
    assert len(TimelineProject.model_validate(project).transitions) == 1
    project["transitions"][0]["outgoing_handle_frames"] = 0
    with pytest.raises(ValidationError, match="outgoing source handles"):
        TimelineProject.model_validate(project)

def test_standalone_audio_clip_uses_samples_without_video_fps() -> None:
    audio_asset = MediaAsset(
        media_id="voiceover",
        media_type="audio",
        media_ref="media/voiceover.wav",
        audio_streams=(
            AudioStream(
                stream_id="stream-0",
                sample_rate=44100,
                channels=2,
                duration_samples=441000,
            ),
        ),
    )
    audio_track = TimelineTrack(
        track_id="voice",
        name="Voiceover",
        kind=TrackKind.AUDIO_DIALOGUE,
        order=0,
    )
    audio_clip = TimelineClip(
        clip_id="voice-1",
        track_id="voice",
        kind=ClipKind.AUDIO,
        timeline_start_frame=0,
        timeline_end_frame=50,
        media_id="voiceover",
        audio=AudioPlacement(
            stream_id="stream-0",
            sample_rate=44100,
            sample_start=0,
            sample_end=88200,
        ),
    )
    project = TimelineProject(
        project_id="audio-only",
        name="Audio-only fixture",
        sequence=SequenceSettings(duration_frames=50),
        tracks=(audio_track,),
        media=(audio_asset,),
        clips=(audio_clip,),
    )
    assert project.clips[0].source_in_frame is None
    assert project.clips[0].audio is not None
    assert project.clips[0].audio.sample_end == 88200


def test_audio_clip_rejects_video_frame_source_timing() -> None:
    with pytest.raises(ValidationError, match="sample timing"):
        TimelineClip(
            clip_id="bad-audio",
            track_id="a1",
            kind=ClipKind.AUDIO,
            timeline_start_frame=0,
            timeline_end_frame=50,
            media_id="audio",
            source_in_frame=0,
            source_out_frame=50,
            source_fps_num=25,
            source_fps_den=1,
            audio=AudioPlacement(
                sample_rate=48000,
                sample_start=0,
                sample_end=96000,
            ),
        )

def test_legacy_frame_based_audio_project_remains_readable() -> None:
    audio_asset = MediaAsset(
        media_id="legacy-audio",
        media_type="audio",
        media_ref="media/legacy-audio.wav",
        audio_streams=(AudioStream(stream_id="stream-0", sample_rate=48000, channels=2),),
    )
    audio_track = TimelineTrack(
        track_id="legacy-a1",
        name="Legacy audio",
        kind=TrackKind.AUDIO_MUSIC,
        order=0,
    )
    legacy_clip = TimelineClip(
        clip_id="legacy-audio-clip",
        track_id="legacy-a1",
        kind=ClipKind.AUDIO,
        timeline_start_frame=0,
        timeline_end_frame=50,
        media_id="legacy-audio",
        source_in_frame=0,
        source_out_frame=100,
        source_fps_num=25,
        source_fps_den=1,
    )
    project = TimelineProject(
        project_id="legacy-audio-project",
        name="Legacy audio fixture",
        sequence=SequenceSettings(duration_frames=50),
        tracks=(audio_track,),
        media=(audio_asset,),
        clips=(legacy_clip,),
    )
    assert project.clips[0].audio is None
    assert project.clips[0].source_out_frame == 100

