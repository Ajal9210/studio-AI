from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from wedding_editor.premiere_bridge import PremiereBridge
from wedding_editor.premiere_snapshot_restore import (
    RESTORE_LIMITATIONS,
    PremiereRestoreError,
    build_restore_xml,
)


def _snapshot(media_a: Path, media_b: Path | None = None) -> dict:
    clips = [{
        "name": media_a.name,
        "start_seconds": 0.0,
        "end_seconds": 2.0,
        "in_seconds": 1.0,
        "out_seconds": 3.0,
        "media_name": media_a.name,
        "media_path": str(media_a),
    }]
    second = []
    if media_b is not None:
        second = [{
            "name": media_b.name,
            "start_seconds": 2.0,
            "end_seconds": 4.0,
            "in_seconds": 0.0,
            "out_seconds": 2.0,
            "media_name": media_b.name,
            "media_path": str(media_b),
        }]
    return {
        "schema": "studio-ai-premiere-sequence-snapshot/1",
        "status": "read",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "project": {"path": "C:/Projects/Test.prproj", "name": "Test"},
        "sequence": {
            "name": "Source Sequence",
            "sequence_id": "seq-1",
            "timebase_ticks": "8467200000",
            "fps_estimate": 30.0,
            "frame_width": "1920",
            "frame_height": "1080",
        },
        "video_tracks": [{"index": 0, "clip_count": 1 + len(second), "clips": clips + second}],
        "audio_tracks": [{"index": 0, "clip_count": 0, "clips": []}],
    }


def test_restore_xml_builds_new_sequence_with_clip_positions_and_media_paths(tmp_path: Path) -> None:
    a = tmp_path / "camera-a.mp4"
    b = tmp_path / "camera-b.mov"
    a.write_bytes(b"a")
    b.write_bytes(b"b")

    xml = build_restore_xml(_snapshot(a, b), sequence_name="Source Sequence - Restored v2")
    root = ET.fromstring(xml)
    sequence = root.find("sequence")

    assert sequence is not None
    assert sequence.findtext("name") == "Source Sequence - Restored v2"
    assert sequence.get("id", "").startswith("studio-ai-restored-sequence-")
    assert sequence.findtext("duration") == "120"
    assert [child.tag for child in sequence][:4] == ["name", "duration", "rate", "timecode"]
    clips = sequence.findall(".//video/track/clipitem")
    assert len(clips) == 2
    assert [(item.findtext("start"), item.findtext("end")) for item in clips] == [
        ("0", "60"), ("60", "120")
    ]
    paths = {node.findtext("pathurl") for node in root.findall(".//file") if node.find("pathurl") is not None}
    assert paths == {a.as_uri(), b.as_uri()}


def test_restore_xml_rejects_offline_media(tmp_path: Path) -> None:
    missing = tmp_path / "offline.mp4"
    with pytest.raises(PremiereRestoreError, match="offline"):
        build_restore_xml(_snapshot(missing))


def test_restore_xml_rejects_non_absolute_media_reference(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x")
    snapshot = _snapshot(path)
    snapshot["video_tracks"][0]["clips"][0]["media_path"] = "relative/clip.mp4"
    with pytest.raises(PremiereRestoreError, match="absolute"):
        build_restore_xml(snapshot)


def test_restore_xml_rejects_invalid_dimensions(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"x")
    snapshot = _snapshot(path)
    snapshot["sequence"]["frame_width"] = "0"
    with pytest.raises(PremiereRestoreError, match="dimensions"):
        build_restore_xml(snapshot)

def test_restore_xml_reuses_media_asset_id_for_repeated_clips(tmp_path: Path) -> None:
    media = tmp_path / "same.mp4"
    media.write_bytes(b"media")
    snapshot = _snapshot(media, media)
    xml = build_restore_xml(snapshot)
    root = ET.fromstring(xml)

    definitions = [
        node for node in root.findall(".//file")
        if node.find("pathurl") is not None
    ]
    assert len(definitions) == 2
    assert {node.findtext("pathurl") for node in definitions} == {media.as_uri()}
    assert len({node.get("id") for node in definitions}) == 1

def test_restore_xml_preserves_audio_track_mapping(tmp_path: Path) -> None:
    media = tmp_path / "camera-with-audio.mp4"
    media.write_bytes(b"media")
    snapshot = _snapshot(media)
    audio_clip = dict(snapshot["video_tracks"][0]["clips"][0])
    audio_clip["name"] = "camera audio"
    snapshot["audio_tracks"] = [{"index": 0, "clip_count": 1, "clips": [audio_clip]}]

    root = ET.fromstring(build_restore_xml(snapshot))
    audio_clipitem = root.find(".//audio/track/clipitem")
    assert audio_clipitem is not None
    assert audio_clipitem.findtext("sourcetrack/mediatype") == "audio"
    assert audio_clipitem.findtext("sourcetrack/trackindex") == "1"

def test_restore_xml_rejects_speed_changed_clip_timing(tmp_path: Path) -> None:
    media = tmp_path / "retimed.mp4"
    media.write_bytes(b"media")
    snapshot = _snapshot(media)
    snapshot["video_tracks"][0]["clips"][0]["end_seconds"] = 3.0

    with pytest.raises(PremiereRestoreError, match="durations differ"):
        build_restore_xml(snapshot)

def test_restored_multi_root_xml_passes_bridge_source_validation(tmp_path: Path) -> None:
    output = tmp_path / "output"
    first_root = tmp_path / "cam-a"
    second_root = tmp_path / "cam-b"
    output.mkdir()
    first_root.mkdir()
    second_root.mkdir()
    first = first_root / "a.mp4"
    second = second_root / "b.mov"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    xml_path = output / "restored.xml"
    xml_path.write_text(build_restore_xml(_snapshot(first, second)), encoding="utf-8")

    bridge = PremiereBridge(output, entitlement_check=lambda: True)
    command = bridge.queue_generated_xml_import(
        str(xml_path), confirmed=True, source_roots=[first_root, second_root]
    )

    assert command["action"] == "import_xml"
    assert command["user_confirmed"] is True
    assert len(command["receipt_id"]) == 32


def test_each_restore_xml_uses_a_unique_sequence_identifier(tmp_path: Path) -> None:
    media = tmp_path / "clip.mp4"
    media.write_bytes(b"media")
    snapshot = _snapshot(media)

    first = ET.fromstring(build_restore_xml(snapshot)).find("sequence")
    second = ET.fromstring(build_restore_xml(snapshot)).find("sequence")

    assert first is not None and second is not None
    assert first.get("id") != second.get("id")


def test_restore_limitations_are_explicitly_documented() -> None:
    assert any("Effects" in item for item in RESTORE_LIMITATIONS)
    assert any("frame rates" in item for item in RESTORE_LIMITATIONS)
    assert any("Speed-changed" in item for item in RESTORE_LIMITATIONS)
