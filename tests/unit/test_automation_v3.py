from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from wedding_editor.automation import export_project_timeline
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import build_policy
from wedding_editor.core.timeline_models import (
    AudioPlacement,
    AudioStream,
    ClipKind,
    MediaAsset,
    SequenceSettings,
    TimelineClip,
    TimelineProject,
    TimelineTrack,
    TimelineTransition,
    TrackKind,
    TransitionKind,
)


def _project() -> TimelineProject:
    camera = MediaAsset(
        media_id="camera-1",
        media_type="video",
        media_ref="camera.mp4",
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
    audio_pack = MediaAsset(
        media_id="audio-pack",
        media_type="audio",
        media_ref="audio-pack.wav",
        audio_streams=(
            AudioStream(
                stream_id="voice",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
            AudioStream(
                stream_id="music",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
            AudioStream(
                stream_id="sfx",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
        ),
    )
    tracks = (
        TimelineTrack(track_id="v1", name="Main", kind=TrackKind.VIDEO, order=0),
        TimelineTrack(
            track_id="v2", name="B-roll", kind=TrackKind.VIDEO_OVERLAY, order=1
        ),
        TimelineTrack(
            track_id="a1", name="Camera audio", kind=TrackKind.AUDIO_SOURCE, order=2
        ),
        TimelineTrack(
            track_id="a2", name="Voiceover", kind=TrackKind.AUDIO_DIALOGUE, order=3
        ),
        TimelineTrack(
            track_id="a3", name="Music", kind=TrackKind.AUDIO_MUSIC, order=4
        ),
        TimelineTrack(track_id="a4", name="SFX", kind=TrackKind.AUDIO_SFX, order=5),
    )
    clips = (
        TimelineClip(
            clip_id="main-a",
            track_id="v1",
            kind=ClipKind.VIDEO,
            timeline_start_frame=0,
            timeline_end_frame=50,
            media_id="camera-1",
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
        ),
        TimelineClip(
            clip_id="main-b",
            track_id="v1",
            kind=ClipKind.VIDEO,
            timeline_start_frame=50,
            timeline_end_frame=100,
            media_id="camera-1",
            source_in_frame=50,
            source_out_frame=100,
            source_fps_num=25,
            source_fps_den=1,
            audio=AudioPlacement(
                stream_id="camera-audio",
                sample_rate=48000,
                sample_start=96000,
                sample_end=192000,
            ),
        ),
        TimelineClip(
            clip_id="broll-1",
            track_id="v2",
            kind=ClipKind.VIDEO,
            timeline_start_frame=20,
            timeline_end_frame=40,
            media_id="camera-1",
            source_in_frame=100,
            source_out_frame=120,
            source_fps_num=25,
            source_fps_den=1,
        ),
        TimelineClip(
            clip_id="voiceover-1",
            track_id="a2",
            kind=ClipKind.AUDIO,
            timeline_start_frame=10,
            timeline_end_frame=60,
            media_id="audio-pack",
            audio=AudioPlacement(
                stream_id="voice",
                sample_rate=48000,
                sample_start=0,
                sample_end=96000,
                gain_db=-3.0,
                fade_in_frames=5,
                fade_out_frames=5,
            ),
        ),
        TimelineClip(
            clip_id="music-1",
            track_id="a3",
            kind=ClipKind.AUDIO,
            timeline_start_frame=0,
            timeline_end_frame=100,
            media_id="audio-pack",
            audio=AudioPlacement(
                stream_id="music",
                sample_rate=48000,
                sample_start=0,
                sample_end=192000,
            ),
        ),
        TimelineClip(
            clip_id="sfx-1",
            track_id="a4",
            kind=ClipKind.AUDIO,
            timeline_start_frame=25,
            timeline_end_frame=35,
            media_id="audio-pack",
            audio=AudioPlacement(
                stream_id="sfx",
                sample_rate=48000,
                sample_start=0,
                sample_end=19200,
            ),
        ),
    )
    transition = TimelineTransition(
        transition_id="dissolve-1",
        from_clip_id="main-a",
        to_clip_id="main-b",
        kind=TransitionKind.DISSOLVE,
        duration_frames=10,
        outgoing_handle_frames=10,
        incoming_handle_frames=10,
    )
    return TimelineProject(
        project_id="project-v3",
        name="Synthetic V3 project",
        sequence=SequenceSettings(duration_frames=100),
        tracks=tracks,
        media=(camera, audio_pack),
        clips=clips,
        transitions=(transition,),
        creative_profile_id="commercial",
    )


def _roots(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    (source / "camera.mp4").write_bytes(b"synthetic-camera-source")
    (source / "audio-pack.wav").write_bytes(b"synthetic-audio-source")
    return source, output


def test_exports_validated_multitrack_edl_v3_to_fresh_output(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    before = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source.iterdir()
    }
    policy = build_policy(sources=(source,), output_root=output)

    report = export_project_timeline(_project(), source_root=source, policy=policy)

    assert report["status"] == "validated_edl_v3"
    assert report["source_files_validated"] == 2
    assert report["video_track_count"] == 2
    assert report["audio_track_count"] == 4
    assert report["video_clip_count"] == 3
    assert report["audio_clip_count"] == 5
    assert report["transition_count"] == 1
    assert report["duration_frames"] == 100
    assert report["xml_export_status"] == "pending_v3_serializer"
    assert report["source_media_opened"] is False
    assert report["source_media_modified"] is False
    assert report["premiere_project_modified"] is False
    assert report["cloud_transfer"] is False

    edl_path = Path(report["edl_v3_json"])
    assert edl_path.is_file()
    payload = json.loads(edl_path.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 3
    assert len(payload["clips"]) == 8
    assert payload["transitions"][0]["kind"] == "dissolve"
    output_root = edl_path.parent
    assert (output_root / "timeline_report.json").is_file()
    manifest_path = Path(report["media_manifest"])
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema"] == "ai-editor-media-manifest/1"
    assert manifest["content_hashes_generated"] is False
    assert manifest["media"][0]["media_ref"] == "camera.mp4"
    assert "source" not in manifest

    after = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source.iterdir()
    }
    assert after == before


def test_rejects_project_media_path_escape_before_claiming_output(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)
    payload = _project().model_dump()
    payload["media"][0]["media_ref"] = "../outside.mp4"
    changed = TimelineProject.model_validate(payload)

    with pytest.raises(MediaError, match="Unsafe project media reference"):
        export_project_timeline(changed, source_root=source, policy=policy)

    assert list(output.iterdir()) == []


def test_rejects_missing_project_media_without_creating_output(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)
    payload = _project().model_dump()
    payload["media"][0]["media_ref"] = "missing.mp4"
    changed = TimelineProject.model_validate(payload)

    with pytest.raises(MediaError, match="missing or cannot be resolved"):
        export_project_timeline(changed, source_root=source, policy=policy)

    assert list(output.iterdir()) == []


def test_rejects_duplicate_media_paths_for_distinct_media_ids(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)
    payload = _project().model_dump()
    duplicate = dict(payload["media"][1])
    duplicate["media_id"] = "same-path-other-id"
    duplicate["media_ref"] = payload["media"][0]["media_ref"]
    payload["media"] = (*payload["media"], duplicate)
    changed = TimelineProject.model_validate(payload)

    with pytest.raises(MediaError, match="same source path"):
        export_project_timeline(changed, source_root=source, policy=policy)

    assert list(output.iterdir()) == []


def test_rejects_source_root_outside_protection_policy(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(MediaError, match="not an approved SOURCE"):
        export_project_timeline(_project(), source_root=outside, policy=policy)

    assert list(output.iterdir()) == []


def test_adapter_failure_does_not_claim_an_output_folder(tmp_path: Path) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)
    payload = _project().model_dump()
    payload["clips"][2]["effects"] = [
        {
            "effect_id": "unsupported",
            "version": "1",
            "support": "native",
        }
    ]
    changed = TimelineProject.model_validate(payload)

    with pytest.raises(MediaError, match="effects not yet supported"):
        export_project_timeline(changed, source_root=source, policy=policy)

    assert list(output.iterdir()) == []




def test_optional_fcp7_xml_is_written_only_for_supported_v3_features(
    tmp_path: Path,
) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)
    payload = _project().model_dump()
    payload["clips"][0]["audio"]["source_audio_policy"] = "mute"
    payload["clips"][1]["audio"]["source_audio_policy"] = "mute"
    payload["clips"][3]["audio"]["gain_db"] = 0.0
    payload["clips"][3]["audio"]["fade_in_frames"] = 0
    payload["clips"][3]["audio"]["fade_out_frames"] = 0
    supported = TimelineProject.model_validate(payload)

    report = export_project_timeline(
        supported,
        source_root=source,
        policy=policy,
        include_fcp7_xml=True,
    )

    assert report["xml_export_status"] == "written"
    xml_path = Path(report["fcp7_xml"])
    assert xml_path.is_file()
    assert xml_path.read_text(encoding="utf-8").startswith("<?xml")
    assert report["source_media_modified"] is False
    assert report["premiere_project_modified"] is False


def test_optional_fcp7_xml_fails_closed_before_output_claim(
    tmp_path: Path,
) -> None:
    source, output = _roots(tmp_path)
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(MediaError, match="gain/pan/fades"):
        export_project_timeline(
            _project(),
            source_root=source,
            policy=policy,
            include_fcp7_xml=True,
        )

    assert list(output.iterdir()) == []
