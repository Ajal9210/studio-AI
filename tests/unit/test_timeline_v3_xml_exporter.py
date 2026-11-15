from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from wedding_editor.analysis.timeline_v3_xml_exporter import build_fcp7_xml_v3
from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)


def _timeline() -> TimelineV3:
    tracks = (
        TimelineTrack(
            track_id="v1", media_type="VIDEO", role="MAIN_VIDEO", index=1, name="Main"
        ),
        TimelineTrack(
            track_id="v2", media_type="VIDEO", role="BROLL", index=2, name="B-roll"
        ),
        TimelineTrack(
            track_id="a1", media_type="AUDIO", role="ORIGINAL_AUDIO",
            index=1, name="Camera audio"
        ),
        TimelineTrack(
            track_id="a2", media_type="AUDIO", role="VOICEOVER", index=2, name="Voiceover"
        ),
        TimelineTrack(
            track_id="a3", media_type="AUDIO", role="MUSIC", index=3, name="Music"
        ),
        TimelineTrack(
            track_id="a4", media_type="AUDIO", role="SFX", index=4, name="SFX"
        ),
    )
    clips = (
        VideoClip(
            clip_id="main-a",
            track_id="v1",
            media_id="camera",
            source_in_frames=0,
            source_out_frames=55,
            source_duration_frames=250,
            source_fps_num=25,
            record_in_frames=0,
            record_out_frames=55,
        ),
        VideoClip(
            clip_id="main-b",
            track_id="v1",
            media_id="camera",
            source_in_frames=45,
            source_out_frames=100,
            source_duration_frames=250,
            source_fps_num=25,
            record_in_frames=45,
            record_out_frames=100,
        ),
        VideoClip(
            clip_id="broll-1",
            track_id="v2",
            media_id="camera",
            source_in_frames=100,
            source_out_frames=120,
            source_duration_frames=250,
            source_fps_num=25,
            record_in_frames=20,
            record_out_frames=40,
        ),
        AudioClip(
            clip_id="original-a",
            track_id="a1",
            media_id="camera",
            source_stream_id="camera-audio",
            audio_role="ORIGINAL_AUDIO",
            source_in_samples=0,
            source_out_samples=105600,
            source_duration_samples=480000,
            source_sample_rate=48000,
            record_in_frames=0,
            record_out_frames=55,
            linked_clip_id="main-a",
        ),
        AudioClip(
            clip_id="original-b",
            track_id="a1",
            media_id="camera",
            source_stream_id="camera-audio",
            audio_role="ORIGINAL_AUDIO",
            source_in_samples=86400,
            source_out_samples=192000,
            source_duration_samples=480000,
            source_sample_rate=48000,
            record_in_frames=45,
            record_out_frames=100,
            linked_clip_id="main-b",
        ),
        AudioClip(
            clip_id="voice-1",
            track_id="a2",
            media_id="audio-pack",
            source_stream_id="voice",
            audio_role="VOICEOVER",
            source_in_samples=0,
            source_out_samples=96000,
            source_duration_samples=480000,
            source_sample_rate=48000,
            record_in_frames=10,
            record_out_frames=60,
        ),
        AudioClip(
            clip_id="music-1",
            track_id="a3",
            media_id="audio-pack",
            source_stream_id="music",
            audio_role="MUSIC",
            source_in_samples=0,
            source_out_samples=192000,
            source_duration_samples=480000,
            source_sample_rate=48000,
            record_in_frames=0,
            record_out_frames=100,
        ),
        AudioClip(
            clip_id="sfx-1",
            track_id="a4",
            media_id="audio-pack",
            source_stream_id="sfx",
            audio_role="SFX",
            source_in_samples=0,
            source_out_samples=19200,
            source_duration_samples=480000,
            source_sample_rate=48000,
            record_in_frames=25,
            record_out_frames=35,
        ),
    )
    return TimelineV3(
        sequence=TimelineSequence(fps_num=25, fps_den=1, audio_sample_rate=48000),
        tracks=tracks,
        clips=clips,
        transitions=(
            TimelineTransition(
                transition_id="dissolve-1",
                from_clip_id="main-a",
                to_clip_id="main-b",
                kind="dissolve",
                duration_frames=10,
                alignment="center",
            ),
        ),
    )


def _manifest() -> dict[str, object]:
    return {
        "schema": "ai-editor-media-manifest/1",
        "path_policy": "relative_to_approved_source_root",
        "media": [
            {
                "media_id": "camera",
                "media_ref": "camera.mp4",
                "media_type": "video",
                "duration_frames": 250,
                "fps_num": 25,
                "fps_den": 1,
                "audio_streams": [
                    {
                        "stream_id": "camera-audio",
                        "sample_rate": 48000,
                        "channels": 2,
                        "duration_samples": 480000,
                        "codec": "aac",
                    }
                ],
            },
            {
                "media_id": "audio-pack",
                "media_ref": "audio-pack.wav",
                "media_type": "audio",
                "duration_frames": None,
                "fps_num": None,
                "fps_den": None,
                "audio_streams": [
                    {
                        "stream_id": "voice",
                        "sample_rate": 48000,
                        "channels": 2,
                        "duration_samples": 480000,
                        "codec": "pcm_s16le",
                    },
                    {
                        "stream_id": "music",
                        "sample_rate": 48000,
                        "channels": 2,
                        "duration_samples": 480000,
                        "codec": "pcm_s16le",
                    },
                    {
                        "stream_id": "sfx",
                        "sample_rate": 48000,
                        "channels": 2,
                        "duration_samples": 480000,
                        "codec": "pcm_s16le",
                    },
                ],
            },
        ],
    }


def _paths(tmp_path: Path) -> dict[str, Path]:
    camera = tmp_path / "camera.mp4"
    audio = tmp_path / "audio-pack.wav"
    camera.write_bytes(b"synthetic-video")
    audio.write_bytes(b"synthetic-audio")
    return {"camera": camera.resolve(), "audio-pack": audio.resolve()}


def test_serializes_video_broll_audio_tracks_and_dissolve(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    before = {key: path.read_bytes() for key, path in paths.items()}

    xml = build_fcp7_xml_v3(
        _timeline(),
        paths,
        media_manifest=_manifest(),
    )
    root = ET.fromstring(xml)

    assert root.tag == "xmeml"
    assert root.attrib["version"] == "5"
    assert root.findtext("./sequence/name") == "KARIMOV PRODUCTION"
    assert root.findtext("./sequence/duration") == "100"

    video_tracks = root.findall("./sequence/media/video/track")
    assert len(video_tracks) == 2
    assert len(video_tracks[0].findall("clipitem")) == 2
    assert len(video_tracks[0].findall("transitionitem")) == 1
    assert video_tracks[0].findtext("./transitionitem/effect/effectid") == "Cross Dissolve"
    assert len(video_tracks[1].findall("clipitem")) == 1

    audio_tracks = root.findall("./sequence/media/audio/track")
    assert len(audio_tracks) == 4
    source_indices = [
        track.findtext("./clipitem/sourcetrack/trackindex")
        for track in audio_tracks
    ]
    assert source_indices == ["1", "1", "2", "3"]
    assert audio_tracks[1].findtext("./clipitem/start") == "10"
    assert audio_tracks[1].findtext("./clipitem/end") == "60"
    assert audio_tracks[2].findtext("./clipitem/out") == "100"
    camera_file = video_tracks[0].find("./clipitem/file")
    assert camera_file is not None
    assert camera_file.findtext("./media/audio/samplecharacteristics/samplerate") == "48000"
    assert camera_file.findtext("./media/audio/channelcount") == "2"

    after = {key: path.read_bytes() for key, path in paths.items()}
    assert after == before


def test_rejects_relative_source_paths() -> None:
    paths = {"camera": Path("camera.mp4"), "audio-pack": Path("audio-pack.wav")}
    with pytest.raises(MediaError, match="must be absolute"):
        build_fcp7_xml_v3(_timeline(), paths, media_manifest=_manifest())


def test_rejects_missing_source_stream_id_in_manifest(tmp_path: Path) -> None:
    manifest = _manifest()
    audio_asset = manifest["media"][1]
    assert isinstance(audio_asset, dict)
    audio_asset["audio_streams"] = audio_asset["audio_streams"][:1]
    with pytest.raises(MediaError, match="Audio stream music is missing"):
        build_fcp7_xml_v3(_timeline(), _paths(tmp_path), media_manifest=manifest)


def test_rejects_non_dissolve_transition_effects(tmp_path: Path) -> None:
    payload = _timeline().model_dump()
    payload["transitions"][0]["kind"] = "whip_pan"
    changed = TimelineV3.model_validate(payload)
    with pytest.raises(MediaError, match="supports dissolve transitions only"):
        build_fcp7_xml_v3(changed, _paths(tmp_path), media_manifest=_manifest())


def test_rejects_unmapped_audio_gain_pan_and_fades(tmp_path: Path) -> None:
    payload = _timeline().model_dump()
    payload["clips"][3]["gain_db"] = -3.0
    changed = TimelineV3.model_validate(payload)
    with pytest.raises(MediaError, match="gain/pan/fades"):
        build_fcp7_xml_v3(changed, _paths(tmp_path), media_manifest=_manifest())


def test_rejects_noncontiguous_track_indices(tmp_path: Path) -> None:
    payload = _timeline().model_dump()
    payload["tracks"][4]["index"] = 4
    payload["tracks"][5]["index"] = 5
    changed = TimelineV3.model_validate(payload)
    with pytest.raises(MediaError, match="contiguous"):
        build_fcp7_xml_v3(changed, _paths(tmp_path), media_manifest=_manifest())


def test_rejects_color_or_opacity_until_xml_mapping_exists(tmp_path: Path) -> None:
    payload = _timeline().model_dump()
    payload["clips"][0]["opacity"] = 0.8
    changed = TimelineV3.model_validate(payload)
    with pytest.raises(MediaError, match="opacity/color"):
        build_fcp7_xml_v3(changed, _paths(tmp_path), media_manifest=_manifest())

