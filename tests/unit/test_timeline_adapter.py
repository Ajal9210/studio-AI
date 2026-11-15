from __future__ import annotations

import pytest

from wedding_editor.analysis.timeline_adapter import project_to_edl_v3
from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_models import (
    AudioPlacement,
    AudioStream,
    ClipKind,
    ColorIntent,
    MediaAsset,
    ParameterValue,
    SequenceSettings,
    TimelineProject,
    TrackKind,
    Transform,
    TransitionKind,
)
from wedding_editor.core.timeline_models import (
    TimelineClip as ProjectClip,
)
from wedding_editor.core.timeline_models import (
    TimelineTrack as ProjectTrack,
)
from wedding_editor.core.timeline_models import (
    TimelineTransition as ProjectTransition,
)


def _project(
    *,
    audio_policy: str = "retain",
    include_audio: bool = True,
    extra_clips: tuple[ProjectClip, ...] = (),
    transitions: tuple[ProjectTransition, ...] = (),
    effects: tuple[object, ...] = (),
    color: ColorIntent | None = None,
    transform: Transform | None = None,
) -> TimelineProject:
    audio_streams = (
        (AudioStream(stream_id="audio-1", sample_rate=48000, channels=2),)
        if include_audio
        else ()
    )
    media = MediaAsset(
        media_id="camera-a",
        media_type="video",
        media_ref="media/camera-a.mp4",
        duration_frames=250,
        fps_num=25,
        fps_den=1,
        audio_streams=audio_streams,
    )
    tracks = (
        ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0),
        ProjectTrack(track_id="v2", name="B-roll", kind=TrackKind.VIDEO_OVERLAY, order=1),
        ProjectTrack(track_id="a1", name="Camera audio", kind=TrackKind.AUDIO_SOURCE, order=2),
    )
    main = ProjectClip(
        clip_id="clip-1",
        track_id="v1",
        kind=ClipKind.VIDEO,
        timeline_start_frame=0,
        timeline_end_frame=100,
        media_id="camera-a",
        source_in_frame=0,
        source_out_frame=100,
        source_fps_num=25,
        source_fps_den=1,
        audio=(
            AudioPlacement(
                stream_id="audio-1",
                sample_rate=48000,
                sample_start=0,
                sample_end=192000,
                source_audio_policy=audio_policy,
            )
            if include_audio
            else None
        ),
        effects=effects,  # type: ignore[arg-type]
        color=color,
        transform=transform,
    )
    broll = ProjectClip(
        clip_id="clip-broll",
        track_id="v2",
        kind=ClipKind.VIDEO,
        timeline_start_frame=20,
        timeline_end_frame=70,
        media_id="camera-a",
        source_in_frame=100,
        source_out_frame=150,
        source_fps_num=25,
        source_fps_den=1,
    )
    return TimelineProject(
        project_id="project-1",
        name="Synthetic timeline",
        sequence=SequenceSettings(duration_frames=150),
        tracks=tracks,
        media=(media,),
        clips=(main, broll, *extra_clips),
        transitions=transitions,
    )


def test_adapts_video_broll_and_original_audio_to_export_edl() -> None:
    timeline = project_to_edl_v3(
        _project(),
        audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
    )
    assert timeline.total_frames == 100
    assert len(timeline.tracks) == 3
    assert {track.role for track in timeline.tracks} == {"MAIN_VIDEO", "BROLL", "ORIGINAL_AUDIO"}
    assert len(timeline.clips) == 3
    original_audio = next(clip for clip in timeline.clips if clip.media_type == "AUDIO")
    assert original_audio.record_in_frames == 0
    assert original_audio.record_out_frames == 100
    assert original_audio.linked_clip_id == "clip-1"
    assert original_audio.source_stream_id == "audio-1"


def test_muted_or_replaced_source_audio_is_not_emitted() -> None:
    timeline = project_to_edl_v3(
        _project(audio_policy="mute"),
        audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
    )
    assert not any(clip.media_type == "AUDIO" for clip in timeline.clips)


def test_original_audio_requires_full_stream_duration_metadata() -> None:
    with pytest.raises(MediaError, match="Full audio duration is required"):
        project_to_edl_v3(_project())


def test_original_audio_requires_audio_source_track() -> None:
    project = _project()
    payload = project.model_dump()
    payload["tracks"] = [track for track in payload["tracks"] if track["kind"] != "audio_source"]
    changed = TimelineProject.model_validate(payload)
    with pytest.raises(MediaError, match="exactly one AUDIO_SOURCE"):
        project_to_edl_v3(
            changed,
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )


def test_rejects_non_video_project_clips() -> None:
    project = _project()
    payload = project.model_dump()
    payload["tracks"][1]["kind"] = "subtitle"
    payload["clips"][1]["kind"] = "subtitle"
    payload["clips"][1]["media_id"] = None
    payload["clips"][1]["source_in_frame"] = None
    payload["clips"][1]["source_out_frame"] = None
    payload["clips"][1]["source_fps_num"] = None
    payload["clips"][1]["source_fps_den"] = None
    payload["clips"][1]["subtitle"] = {
        "text": "hello",
        "language": "en",
        "template_id": "basic",
        "template_version": "1",
    }
    changed = TimelineProject.model_validate(payload)
    with pytest.raises(MediaError, match="Track kind is not supported"):
        project_to_edl_v3(changed)


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        (TransitionKind.DISSOLVE, "dissolve"),
        (TransitionKind.FADE_FROM_BLACK, "fade_from_black"),
        (TransitionKind.FADE_TO_BLACK, "fade_to_black"),
        (TransitionKind.WHIP_PAN, "whip_pan"),
        (TransitionKind.ZOOM_BLUR, "zoom_blur"),
        (TransitionKind.GLITCH, "glitch"),
        (TransitionKind.FILM_BURN, "film_burn"),
    ],
)
def test_maps_non_cut_transition_handles_to_sequence_overlap(
    kind: TransitionKind,
    expected: str,
) -> None:
    media = MediaAsset(
        media_id="camera-a",
        media_type="video",
        media_ref="media/camera-a.mp4",
        duration_frames=250,
        fps_num=25,
        fps_den=1,
        audio_streams=(
            AudioStream(
                stream_id="camera-audio",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
        ),
    )
    track = ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0)
    audio_track = ProjectTrack(
        track_id="a1", name="Camera audio", kind=TrackKind.AUDIO_SOURCE, order=1
    )
    first = ProjectClip(
        clip_id="first",
        track_id="v1",
        kind=ClipKind.VIDEO,
        timeline_start_frame=0,
        timeline_end_frame=50,
        media_id="camera-a",
        source_in_frame=0,
        source_out_frame=50,
        source_fps_num=25,
        source_fps_den=1,
        audio=AudioPlacement(
            stream_id="camera-audio",
            sample_rate=48000,
            sample_start=0,
            sample_end=96000,
        ),
    )
    second = ProjectClip(
        clip_id="second",
        track_id="v1",
        kind=ClipKind.VIDEO,
        timeline_start_frame=50,
        timeline_end_frame=100,
        media_id="camera-a",
        source_in_frame=10,
        source_out_frame=60,
        source_fps_num=25,
        source_fps_den=1,
        audio=AudioPlacement(
            stream_id="camera-audio",
            sample_rate=48000,
            sample_start=96000,
            sample_end=192000,
        ),
    )
    transition = ProjectTransition(
        transition_id="tr1",
        from_clip_id="first",
        to_clip_id="second",
        kind=kind,
        duration_frames=10,
        outgoing_handle_frames=10,
        incoming_handle_frames=10,
    )
    project = TimelineProject(
        project_id="project-transition",
        name="Transition fixture",
        sequence=SequenceSettings(duration_frames=100),
        tracks=(track, audio_track),
        media=(media,),
        clips=(first, second),
        transitions=(transition,),
    )
    timeline = project_to_edl_v3(project)
    assert len(timeline.transitions) == 1
    assert timeline.transitions[0].kind == expected
    assert timeline.transitions[0].duration_frames == 10
    first_export = next(clip for clip in timeline.clips if clip.clip_id == "first")
    second_export = next(clip for clip in timeline.clips if clip.clip_id == "second")
    assert first_export.source_out_frames == 55
    assert first_export.record_out_frames == 55
    assert second_export.source_in_frames == 5
    assert second_export.record_in_frames == 45
    assert first_export.record_out_frames - second_export.record_in_frames == 10
    first_audio = next(
        clip for clip in timeline.clips if clip.clip_id == "first:original-audio"
    )
    second_audio = next(
        clip for clip in timeline.clips if clip.clip_id == "second:original-audio"
    )
    assert first_audio.record_out_frames == first_export.record_out_frames
    assert second_audio.record_in_frames == second_export.record_in_frames
    assert first_audio.source_out_samples == 105600
    assert second_audio.source_in_samples == 86400
    assert first_audio.fade_out_frames == 5
    assert second_audio.fade_in_frames == 5


def test_transition_handle_requirement_scales_with_source_fps() -> None:
    media = MediaAsset(
        media_id="camera-60",
        media_type="video",
        media_ref="media/camera-60.mp4",
        duration_frames=1000,
        fps_num=60,
        fps_den=1,
    )
    track = ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0)
    first = ProjectClip(
        clip_id="first-60",
        track_id="v1",
        kind=ClipKind.VIDEO,
        timeline_start_frame=0,
        timeline_end_frame=50,
        media_id="camera-60",
        source_in_frame=0,
        source_out_frame=120,
        source_fps_num=60,
        source_fps_den=1,
    )
    second = ProjectClip(
        clip_id="second-60",
        track_id="v1",
        kind=ClipKind.VIDEO,
        timeline_start_frame=50,
        timeline_end_frame=100,
        media_id="camera-60",
        source_in_frame=120,
        source_out_frame=240,
        source_fps_num=60,
        source_fps_den=1,
    )
    transition = ProjectTransition(
        transition_id="tr-60",
        from_clip_id="first-60",
        to_clip_id="second-60",
        kind=TransitionKind.DISSOLVE,
        duration_frames=10,
        outgoing_handle_frames=10,
        incoming_handle_frames=10,
    )
    project = TimelineProject(
        project_id="project-60",
        name="60 fps transition fixture",
        sequence=SequenceSettings(duration_frames=100, fps_num=25, fps_den=1),
        tracks=(track,),
        media=(media,),
        clips=(first, second),
        transitions=(transition,),
    )
    with pytest.raises(MediaError, match="insufficient outgoing"):
        project_to_edl_v3(project)


def test_cut_transition_does_not_create_overlap_effect() -> None:
    media = MediaAsset(
        media_id="camera-cut",
        media_type="video",
        media_ref="media/camera-cut.mp4",
        duration_frames=200,
        fps_num=25,
        fps_den=1,
    )
    track = ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0)
    first = ProjectClip(
        clip_id="cut-a", track_id="v1", kind=ClipKind.VIDEO,
        timeline_start_frame=0, timeline_end_frame=50, media_id="camera-cut",
        source_in_frame=0, source_out_frame=50, source_fps_num=25, source_fps_den=1,
    )
    second = ProjectClip(
        clip_id="cut-b", track_id="v1", kind=ClipKind.VIDEO,
        timeline_start_frame=50, timeline_end_frame=100, media_id="camera-cut",
        source_in_frame=50, source_out_frame=100, source_fps_num=25, source_fps_den=1,
    )
    cut = ProjectTransition(
        transition_id="cut-1", from_clip_id="cut-a", to_clip_id="cut-b",
        kind=TransitionKind.CUT, duration_frames=0,
    )
    project = TimelineProject(
        project_id="cut-project", name="Cut fixture",
        sequence=SequenceSettings(duration_frames=100), tracks=(track,),
        media=(media,), clips=(first, second), transitions=(cut,),
    )
    timeline = project_to_edl_v3(project)
    assert timeline.transitions == ()
    assert timeline.total_frames == 100

def test_maps_resolved_color_look_parameters() -> None:
    color = ColorIntent(
        look_id="cinematic",
        version="1",
        support="native",
        resolved_parameters=(
            ParameterValue(key="exposure", value=0.5),
            ParameterValue(key="saturation", value=0.9),
        ),
    )
    timeline = project_to_edl_v3(
        _project(color=color),
        audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
    )
    video = next(clip for clip in timeline.clips if clip.media_type == "VIDEO")
    assert video.color_look is not None
    assert video.color_look.exposure == 0.5
    assert video.color_look.saturation == 0.9


def test_unresolved_color_look_is_rejected() -> None:
    color = ColorIntent(look_id="unknown", version="1", support="unresolved")
    with pytest.raises(MediaError, match="not been resolved"):
        project_to_edl_v3(
            _project(color=color),
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )


def test_rejects_unsupported_transform_parameters() -> None:
    transform = Transform(scale_x=1.2)
    with pytest.raises(MediaError, match="transform parameters"):
        project_to_edl_v3(
            _project(transform=transform),
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )


def test_maps_opacity_without_losing_clip_timing() -> None:
    transform = Transform(opacity=0.75)
    timeline = project_to_edl_v3(
        _project(transform=transform),
        audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
    )
    video = next(clip for clip in timeline.clips if clip.media_type == "VIDEO")
    assert video.opacity == 0.75


def test_rejects_effects_until_effect_mapping_is_implemented() -> None:
    from wedding_editor.core.timeline_models import EffectIntent

    effect = EffectIntent(effect_id="blur", version="1", support="native")
    with pytest.raises(MediaError, match="effects not yet supported"):
        project_to_edl_v3(
            _project(effects=(effect,)),
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )


def test_rejects_duplicate_track_order_within_media_type() -> None:
    project = _project()
    payload = project.model_dump()
    payload["tracks"][1]["order"] = 0
    changed = TimelineProject.model_validate(payload)
    with pytest.raises(MediaError, match="Duplicate track order"):
        project_to_edl_v3(changed)


def test_rejects_non_unit_playback_rate() -> None:
    project = _project()
    payload = project.model_dump()
    payload["clips"][0]["playback_rate"] = {"numerator": 2, "denominator": 1}
    changed = TimelineProject.model_validate(payload)
    with pytest.raises(MediaError, match="Retimed clip"):
        project_to_edl_v3(
            changed,
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )

def _external_audio_project(*, include_durations: bool = True) -> TimelineProject:
    duration = 480000 if include_durations else None
    media = MediaAsset(
        media_id="audio-pack",
        media_type="audio",
        media_ref="media/audio-pack.wav",
        audio_streams=(
            AudioStream(
                stream_id="voice",
                sample_rate=44100,
                channels=2,
                duration_samples=441000 if include_durations else None,
            ),
            AudioStream(
                stream_id="music",
                sample_rate=48000,
                channels=2,
                duration_samples=duration,
            ),
            AudioStream(
                stream_id="sfx",
                sample_rate=48000,
                channels=2,
                duration_samples=duration,
            ),
        ),
    )
    tracks = (
        ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0),
        ProjectTrack(track_id="a1", name="Voiceover", kind=TrackKind.AUDIO_DIALOGUE, order=1),
        ProjectTrack(track_id="a2", name="Music", kind=TrackKind.AUDIO_MUSIC, order=2),
        ProjectTrack(track_id="a3", name="SFX", kind=TrackKind.AUDIO_SFX, order=3),
    )
    clips = (
        ProjectClip(
            clip_id="voiceover-1",
            track_id="a1",
            kind=ClipKind.AUDIO,
            timeline_start_frame=10,
            timeline_end_frame=60,
            media_id="audio-pack",
            audio=AudioPlacement(
                stream_id="voice",
                sample_rate=44100,
                sample_start=0,
                sample_end=88200,
                gain_db=-3.0,
                pan=-0.25,
                fade_in_frames=5,
                fade_out_frames=5,
            ),
        ),
        ProjectClip(
            clip_id="music-1",
            track_id="a2",
            kind=ClipKind.AUDIO,
            timeline_start_frame=0,
            timeline_end_frame=50,
            media_id="audio-pack",
            audio=AudioPlacement(
                stream_id="music",
                sample_rate=48000,
                sample_start=4800,
                sample_end=100800,
            ),
        ),
        ProjectClip(
            clip_id="sfx-1",
            track_id="a3",
            kind=ClipKind.AUDIO,
            timeline_start_frame=25,
            timeline_end_frame=50,
            media_id="audio-pack",
            enabled=False,
            audio=AudioPlacement(
                stream_id="sfx",
                sample_rate=48000,
                sample_start=0,
                sample_end=48000,
            ),
        ),
    )
    return TimelineProject(
        project_id="audio-project",
        name="Synthetic audio project",
        sequence=SequenceSettings(duration_frames=100),
        tracks=tracks,
        media=(media,),
        clips=clips,
    )


def test_maps_voiceover_music_and_sfx_with_native_sample_rates() -> None:
    timeline = project_to_edl_v3(_external_audio_project())
    audio_clips = {clip.clip_id: clip for clip in timeline.clips}
    assert set(audio_clips) == {"voiceover-1", "music-1", "sfx-1"}
    voiceover = audio_clips["voiceover-1"]
    assert voiceover.audio_role == "VOICEOVER"
    assert voiceover.source_sample_rate == 44100
    assert voiceover.record_in_frames == 10
    assert voiceover.record_out_frames == 60
    assert voiceover.gain_db == -3.0
    assert voiceover.pan == -0.25
    assert voiceover.fade_in_frames == 5
    assert voiceover.fade_out_frames == 5
    assert audio_clips["music-1"].audio_role == "MUSIC"
    assert audio_clips["sfx-1"].audio_role == "SFX"
    assert audio_clips["sfx-1"].muted is True


def test_external_audio_requires_authoritative_stream_duration() -> None:
    with pytest.raises(MediaError, match="Full audio duration is required"):
        project_to_edl_v3(_external_audio_project(include_durations=False))


def test_external_audio_clip_rejects_video_media_reference() -> None:
    project = _external_audio_project().model_dump()
    project["media"][0]["media_type"] = "video"
    project["media"][0]["fps_num"] = 25
    project["media"][0]["fps_den"] = 1
    with pytest.raises(Exception, match="audio clip requires audio media"):
        TimelineProject.model_validate(project)


def test_external_audio_clip_uses_explicit_stream_for_multistream_media() -> None:
    project = _external_audio_project().model_dump()
    project["clips"][0]["audio"]["stream_id"] = None
    with pytest.raises(Exception, match="must identify its stream"):
        TimelineProject.model_validate(project)


def test_external_audio_rejects_sample_rate_mismatch() -> None:
    project = _external_audio_project().model_dump()
    project["clips"][0]["audio"]["sample_rate"] = 48000
    with pytest.raises(Exception, match="sample rate differs from stream"):
        TimelineProject.model_validate(project)


def test_legacy_frame_based_audio_is_readable_but_not_silently_exported() -> None:
    audio_asset = MediaAsset(
        media_id="legacy-audio",
        media_type="audio",
        media_ref="media/legacy-audio.wav",
        audio_streams=(AudioStream(stream_id="stream-0", sample_rate=48000, channels=2),),
    )
    project = TimelineProject(
        project_id="legacy-audio-project",
        name="Legacy audio fixture",
        sequence=SequenceSettings(duration_frames=50),
        tracks=(
            ProjectTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0),
            ProjectTrack(track_id="a1", name="Music", kind=TrackKind.AUDIO_MUSIC, order=1),
        ),
        media=(audio_asset,),
        clips=(
            ProjectClip(
                clip_id="legacy-audio-clip",
                track_id="a1",
                kind=ClipKind.AUDIO,
                timeline_start_frame=0,
                timeline_end_frame=50,
                media_id="legacy-audio",
                source_in_frame=0,
                source_out_frame=100,
                source_fps_num=25,
                source_fps_den=1,
            ),
        ),
    )
    with pytest.raises(MediaError, match="requires sample-based migration"):
        project_to_edl_v3(project)


def test_detached_original_audio_requires_explicit_audio_clip() -> None:
    with pytest.raises(MediaError, match="Detached original audio"):
        project_to_edl_v3(
            _project(audio_policy="detached"),
            audio_stream_durations_samples={("camera-a", "audio-1"): 480000},
        )

