from __future__ import annotations

import pytest
from pydantic import ValidationError

from wedding_editor.core.timeline_v3 import (
    AudioClip,
    ColorLook,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)


def _tracks() -> tuple[TimelineTrack, ...]:
    return (
        TimelineTrack(track_id="v1", media_type="VIDEO", role="MAIN_VIDEO", index=1, name="Main"),
        TimelineTrack(track_id="v2", media_type="VIDEO", role="BROLL", index=2, name="B-roll"),
        TimelineTrack(
            track_id="a1", media_type="AUDIO", role="ORIGINAL_AUDIO", index=1, name="Camera audio"
        ),
        TimelineTrack(
            track_id="a2", media_type="AUDIO", role="MUSIC", index=2, name="Music"
        ),
        TimelineTrack(
            track_id="a3", media_type="AUDIO", role="VOICEOVER", index=3, name="Voiceover"
        ),
    )


def _video(
    clip_id: str = "v-clip-1",
    *,
    track_id: str = "v1",
    start: int = 0,
    end: int = 100,
    source_in: int = 0,
    source_out: int | None = None,
    source_duration: int = 200,
    color_look: ColorLook | None = None,
) -> VideoClip:
    return VideoClip(
        clip_id=clip_id,
        track_id=track_id,
        media_id=f"media-{clip_id}",
        source_in_frames=source_in,
        source_out_frames=source_out if source_out is not None else source_in + (end - start),
        source_duration_frames=source_duration,
        source_fps_num=25,
        record_in_frames=start,
        record_out_frames=end,
        color_look=color_look,
    )


def _audio(
    clip_id: str = "a-clip-1",
    *,
    track_id: str = "a2",
    role: str = "MUSIC",
    start: int = 0,
    end: int = 100,
    linked_clip_id: str | None = None,
    fade_in: int = 0,
    fade_out: int = 0,
) -> AudioClip:
    return AudioClip(
        clip_id=clip_id,
        track_id=track_id,
        media_id=f"media-{clip_id}",
        source_stream_id="stream-1",
        audio_role=role,
        source_in_samples=0,
        source_out_samples=(end - start) * 1920,
        source_duration_samples=384000,
        source_sample_rate=48000,
        record_in_frames=start,
        record_out_frames=end,
        linked_clip_id=linked_clip_id,
        fade_in_frames=fade_in,
        fade_out_frames=fade_out,
    )


def test_accepts_video_audio_and_overlay_tracks() -> None:
    main = _video()
    overlay = _video("broll-1", track_id="v2", start=20, end=80)
    music = _audio()
    voice = _audio("voice-1", track_id="a3", role="VOICEOVER", start=10, end=90)
    timeline = TimelineV3(
        sequence=TimelineSequence(),
        tracks=_tracks(),
        clips=(main, overlay, music, voice),
    )
    assert timeline.total_frames == 100


def test_original_audio_must_link_and_align_to_video() -> None:
    main = _video()
    original = _audio(
        "original-1",
        track_id="a1",
        role="ORIGINAL_AUDIO",
        linked_clip_id=main.clip_id,
    )
    timeline = TimelineV3(tracks=_tracks(), clips=(main, original))
    assert timeline.total_frames == 100


def test_original_audio_without_link_is_rejected() -> None:
    with pytest.raises(ValidationError, match="must link"):
        _audio(role="ORIGINAL_AUDIO", track_id="a1")


def test_original_audio_must_match_video_record_range() -> None:
    main = _video()
    original = _audio(
        "original-1",
        track_id="a1",
        role="ORIGINAL_AUDIO",
        start=1,
        linked_clip_id=main.clip_id,
    )
    with pytest.raises(ValidationError, match="must align"):
        TimelineV3(tracks=_tracks(), clips=(main, original))


def test_duplicate_track_ids_are_rejected() -> None:
    tracks = _tracks()
    with pytest.raises(ValidationError, match="Duplicate track_id"):
        TimelineV3(tracks=(tracks[0], tracks[0]), clips=())


def test_duplicate_track_slots_are_rejected() -> None:
    tracks = _tracks()
    duplicate = TimelineTrack(
        track_id="v3", media_type="VIDEO", role="OVERLAY", index=1, name="Duplicate"
    )
    with pytest.raises(ValidationError, match="Duplicate track media_type/index"):
        TimelineV3(tracks=(*tracks, duplicate), clips=())


def test_track_role_must_match_media_type() -> None:
    with pytest.raises(ValidationError, match="VIDEO track"):
        TimelineTrack(
            track_id="bad", media_type="VIDEO", role="MUSIC", index=1, name="Invalid"
        )


def test_clip_must_reference_existing_track() -> None:
    clip = _video(track_id="missing")
    with pytest.raises(ValidationError, match="Unknown track_id"):
        TimelineV3(tracks=_tracks(), clips=(clip,))


def test_clip_media_type_must_match_track() -> None:
    audio = _audio()
    with pytest.raises(ValidationError, match="media_type does not match"):
        TimelineV3(tracks=_tracks(), clips=(_video(track_id="a2"), audio))


def test_audio_role_must_match_track_role() -> None:
    audio = _audio(track_id="a3", role="MUSIC")
    with pytest.raises(ValidationError, match="role does not match"):
        TimelineV3(tracks=_tracks(), clips=(audio,))


def test_main_video_gap_is_rejected() -> None:
    first = _video("first", start=0, end=40)
    second = _video("second", start=50, end=100, source_in=100, source_out=150)
    with pytest.raises(ValidationError, match="Gap in MAIN_VIDEO"):
        TimelineV3(tracks=_tracks(), clips=(first, second))


def test_main_video_overlap_requires_transition() -> None:
    first = _video("first", start=0, end=60)
    second = _video("second", start=50, end=100, source_in=100, source_out=150)
    with pytest.raises(ValidationError, match="requires an explicit transition"):
        TimelineV3(tracks=_tracks(), clips=(first, second))


def test_main_video_transition_must_match_overlap() -> None:
    first = _video("first", start=0, end=60)
    second = _video("second", start=50, end=100, source_in=100, source_out=150)
    transition = TimelineTransition(
        transition_id="tr1",
        from_clip_id="first",
        to_clip_id="second",
        kind="dissolve",
        duration_frames=8,
    )
    with pytest.raises(ValidationError, match="must equal"):
        TimelineV3(tracks=_tracks(), clips=(first, second), transitions=(transition,))


def test_valid_main_video_transition() -> None:
    first = _video("first", start=0, end=60)
    second = _video("second", start=50, end=100, source_in=100, source_out=150)
    transition = TimelineTransition(
        transition_id="tr1",
        from_clip_id="first",
        to_clip_id="second",
        kind="dissolve",
        duration_frames=10,
    )
    timeline = TimelineV3(tracks=_tracks(), clips=(first, second), transitions=(transition,))
    assert timeline.total_frames == 100


def test_transition_cannot_reference_audio_clip() -> None:
    main = _video()
    music = _audio()
    transition = TimelineTransition(
        transition_id="tr1",
        from_clip_id=main.clip_id,
        to_clip_id=music.clip_id,
        kind="dissolve",
        duration_frames=10,
    )
    with pytest.raises(ValidationError, match="two video clips"):
        TimelineV3(tracks=_tracks(), clips=(main, music), transitions=(transition,))


def test_color_look_is_bounded_and_declarative() -> None:
    look = ColorLook(look_id="cinematic", exposure=0.5, saturation=0.9, intensity=0.8)
    assert _video(color_look=look).color_look == look
    with pytest.raises(ValidationError):
        ColorLook(look_id="bad", exposure=9.0)


def test_audio_fades_cannot_exceed_clip_duration() -> None:
    with pytest.raises(ValidationError, match="fades exceed"):
        _audio(fade_in=60, fade_out=50)


def test_audio_source_range_cannot_exceed_source_duration() -> None:
    with pytest.raises(ValidationError, match="source range exceeds"):
        AudioClip(
            clip_id="bad",
            track_id="a2",
            media_id="m",
            source_stream_id="stream-1",
            audio_role="MUSIC",
            source_in_samples=0,
            source_out_samples=100001,
            source_duration_samples=100000,
            source_sample_rate=48000,
            record_in_frames=0,
            record_out_frames=100,
        )


def test_video_source_range_cannot_exceed_source_duration() -> None:
    with pytest.raises(ValidationError, match="source range exceeds"):
        _video(source_out=201, source_duration=200)


def test_video_speed_is_one_until_retiming_is_implemented() -> None:
    with pytest.raises(ValidationError, match=r"speed=1\.0"):
        VideoClip(
            clip_id="retimed",
            track_id="v1",
            media_id="m",
            source_in_frames=0,
            source_out_frames=100,
            source_duration_frames=100,
            source_fps_num=25,
            record_in_frames=0,
            record_out_frames=50,
            speed=2.0,
        )


def test_schema_version_is_three() -> None:
    assert TimelineV3.model_fields["schema_version"].default == 3
    with pytest.raises(ValidationError):
        TimelineV3(schema_version=2, tracks=(), clips=())


def test_empty_timeline_has_zero_frames() -> None:
    timeline = TimelineV3(tracks=(), clips=())
    assert timeline.total_frames == 0


def test_transition_must_connect_adjacent_main_video_clips() -> None:
    first = _video("first", start=0, end=100)
    second = _video("second", start=50, end=150)
    third = _video("third", start=75, end=125, source_out=50)
    transitions = (
        TimelineTransition(
            transition_id="tr1", from_clip_id="first", to_clip_id="second",
            kind="dissolve", duration_frames=50
        ),
        TimelineTransition(
            transition_id="tr2", from_clip_id="second", to_clip_id="third",
            kind="dissolve", duration_frames=75
        ),
        TimelineTransition(
            transition_id="tr3", from_clip_id="first", to_clip_id="third",
            kind="dissolve", duration_frames=25
        ),
    )
    with pytest.raises(ValidationError, match="adjacent MAIN_VIDEO"):
        TimelineV3(tracks=_tracks(), clips=(first, second, third), transitions=transitions)


def test_video_source_and_record_duration_must_conform() -> None:
    invalid = _video("bad", start=0, end=90, source_out=100)
    with pytest.raises(ValidationError, match="source/record duration mismatch"):
        TimelineV3(tracks=_tracks(), clips=(invalid,))


def test_audio_source_and_record_duration_must_conform() -> None:
    invalid = AudioClip(
        clip_id="bad-audio", track_id="a2", media_id="m",
        source_stream_id="stream-1", audio_role="MUSIC",
        source_in_samples=0, source_out_samples=48000, source_duration_samples=96000,
        source_sample_rate=48000, record_in_frames=0, record_out_frames=100,
    )
    with pytest.raises(ValidationError, match="source/record duration mismatch"):
        TimelineV3(tracks=_tracks(), clips=(invalid,))


