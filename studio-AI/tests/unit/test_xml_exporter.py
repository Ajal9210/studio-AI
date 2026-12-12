from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from wedding_editor.analysis.xml_exporter import AudioStreamInfo, build_fcp7_xml
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem, Transition


def _edl(
    *,
    sequence: EDLSchema | None = None,
    **item_changes: object,
) -> EDL:
    item_data: dict[str, object] = {
        "media_id": "media-a",
        "src_in_frames": 10,
        "src_out_frames": 488,
        "rec_in_frames": 0,
        "rec_out_frames": 239,
        "src_fps_num": 50,
        "src_fps_den": 1,
    }
    item_data.update(item_changes)
    item = TimelineItem.model_validate(item_data)
    return EDL(sequence=sequence or EDLSchema(), items=(item,))


def _export(
    edl: EDL | None = None,
    *,
    path: str = r"F:\Transfer_Abdulloh\clip one.mp4",
    duration: int = 1000,
    sequence_name: str = "Wedding & Ceremony",
) -> str:
    return build_fcp7_xml(
        edl or _edl(),
        {"media-a": path},
        media_durations={"media-a": duration},
        sequence_name=sequence_name,
    )


def test_exports_well_formed_fcp7_xml_with_mixed_rate_offsets() -> None:
    edl = _edl(src_in_frames=11, src_out_frames=489)
    root = ET.fromstring(_export(edl))
    assert root.tag == "xmeml"
    assert root.findtext("./sequence/name") == "Wedding & Ceremony"
    assert root.findtext("./sequence/duration") == "239"
    clip = root.find("./sequence/media/video/track/clipitem")
    assert clip is not None
    assert clip.findtext("in") == "5"
    assert clip.findtext("out") == "244"
    assert clip.findtext("mixedratesoffset") == "1"
    assert clip.findtext("start") == "0"
    assert clip.findtext("end") == "239"
    assert clip.findtext("./rate/timebase") == "25"
    assert clip.findtext("./file/rate/timebase") == "50"
    assert clip.findtext("./file/duration") == "1000"
    assert clip.findtext("./file/pathurl") == "file:///F:/Transfer_Abdulloh/clip%20one.mp4"


def test_ntsc_rate_uses_integer_timebase_and_flag() -> None:
    sequence = EDLSchema(sequence_fps_num=30000, sequence_fps_den=1001)
    edl = _edl(
        sequence=sequence,
        src_in_frames=0,
        src_out_frames=500,
        rec_out_frames=300,
        src_fps_num=50,
    )
    root = ET.fromstring(_export(edl, duration=1000))
    rate = root.find("./sequence/rate")
    assert rate is not None
    assert rate.findtext("timebase") == "30"
    assert rate.findtext("ntsc") == "TRUE"
    assert root.findtext("./sequence/timecode/displayformat") == "DF"


def test_23976_rate_is_non_drop_frame() -> None:
    sequence = EDLSchema(sequence_fps_num=24000, sequence_fps_den=1001)
    edl = _edl(
        sequence=sequence,
        src_in_frames=0,
        src_out_frames=500,
        rec_out_frames=240,
    )
    root = ET.fromstring(_export(edl, duration=1000))
    assert root.findtext("./sequence/rate/timebase") == "24"
    assert root.findtext("./sequence/rate/ntsc") == "TRUE"
    assert root.findtext("./sequence/timecode/displayformat") == "NDF"


def test_unrepresentable_rational_rate_is_rejected() -> None:
    sequence = EDLSchema(sequence_fps_num=50, sequence_fps_den=2)
    edl = _edl(sequence=sequence)
    with pytest.raises(MediaError, match="cannot represent frame rate"):
        _export(edl)


def test_missing_media_path_is_rejected() -> None:
    with pytest.raises(MediaError, match="Missing source path"):
        build_fcp7_xml(_edl(), {}, media_durations={"media-a": 1000})


def test_relative_media_path_is_rejected() -> None:
    with pytest.raises(MediaError, match="must be absolute"):
        _export(path="relative/clip.mp4")


def test_missing_full_media_duration_is_rejected() -> None:
    with pytest.raises(MediaError, match="Missing full source duration"):
        build_fcp7_xml(_edl(), {"media-a": r"F:\clip.mp4"}, media_durations={})


def test_too_short_full_media_duration_is_rejected() -> None:
    with pytest.raises(MediaError, match="Invalid full source duration"):
        _export(duration=487)


def test_non_video_items_are_rejected() -> None:
    edl = _edl(kind="TITLE")
    with pytest.raises(MediaError, match="supports VIDEO only"):
        _export(edl, path=r"F:\clip.mp4")


def test_retimed_items_are_rejected() -> None:
    edl = _edl(speed=1.5)
    with pytest.raises(MediaError, match="retimed clips"):
        _export(edl, path=r"F:\clip.mp4")


def test_non_cut_transitions_are_rejected() -> None:
    edl = _edl(transition_out=Transition(kind="dissolve", duration_frames=12))
    with pytest.raises(MediaError, match="cut transitions only"):
        _export(edl, path=r"F:\clip.mp4")


def test_empty_sequence_name_is_rejected() -> None:
    with pytest.raises(MediaError, match="Sequence name"):
        _export(sequence_name="  ")

def test_exports_each_source_clip_audio_stream_to_audio_track() -> None:
    edl = _edl()
    root = ET.fromstring(
        build_fcp7_xml(
            edl,
            {"media-a": r"F:\clip.mp4"},
            media_durations={"media-a": 1000},
            audio_streams={
                "media-a": (
                    AudioStreamInfo(
                        track_index=1, sample_rate=48000, channels=2,
                        duration_samples=960000,
                    ),
                )
            },
        )
    )
    assert root.findtext("./sequence/media/audio/numOutputChannels") == "2"
    audio_track = root.find("./sequence/media/audio/track")
    assert audio_track is not None
    clip = audio_track.find("clipitem")
    assert clip is not None
    assert clip.findtext("start") == "0"
    assert clip.findtext("end") == "239"
    assert clip.findtext("in") == "5"
    assert clip.findtext("out") == "244"
    assert clip.findtext("./sourcetrack/mediatype") == "audio"
    assert clip.findtext("./sourcetrack/trackindex") == "1"
    assert clip.findtext("./file/pathurl") == "file:///F:/clip.mp4"


def test_exports_multiple_audio_streams_to_separate_tracks() -> None:
    root = ET.fromstring(
        build_fcp7_xml(
            _edl(),
            {"media-a": r"F:\clip.mp4"},
            media_durations={"media-a": 1000},
            audio_streams={
                "media-a": (
                    AudioStreamInfo(1, 48000, 2, 960000),
                    AudioStreamInfo(2, 48000, 2, 960000),
                )
            },
        )
    )
    tracks = root.findall("./sequence/media/audio/track")
    assert len(tracks) == 2
    assert [track.findtext("./clipitem/sourcetrack/trackindex") for track in tracks] == [
        "1", "2"
    ]


def test_audio_metadata_must_cover_every_edl_media_id() -> None:
    with pytest.raises(MediaError, match="Missing audio stream metadata"):
        build_fcp7_xml(
            _edl(),
            {"media-a": r"F:\clip.mp4"},
            media_durations={"media-a": 1000},
            audio_streams={},
        )


def test_audio_stream_duration_must_cover_selected_video_range() -> None:
    with pytest.raises(MediaError, match="shorter than selected video range"):
        build_fcp7_xml(
            _edl(),
            {"media-a": r"F:\clip.mp4"},
            media_durations={"media-a": 1000},
            audio_streams={
                "media-a": (AudioStreamInfo(1, 48000, 2, 1000),)
            },
        )


def test_audio_stream_metadata_rejects_nonzero_start_offset() -> None:
    with pytest.raises(ValueError, match="Non-zero audio stream start offsets"):
        AudioStreamInfo(1, 48000, 2, 960000, start_offset_samples=100)


def test_audio_streams_without_music_and_music_can_share_audio_section(
    tmp_path: Path,
) -> None:
    music = tmp_path / "music.wav"
    music.write_bytes(b"synthetic")
    root = ET.fromstring(
        build_fcp7_xml(
            _edl(),
            {"media-a": r"F:\clip.mp4"},
            media_durations={"media-a": 1000},
            music_path=music,
            music_duration_frames=100,
            audio_streams={
                "media-a": (AudioStreamInfo(1, 48000, 2, 960000),)
            },
        )
    )
    audio_tracks = root.findall("./sequence/media/audio/track")
    assert len(audio_tracks) == 2
    assert audio_tracks[0].find("./clipitem/sourcetrack/trackindex") is not None
    assert audio_tracks[1].findtext("./clipitem/name") == "music.wav"


