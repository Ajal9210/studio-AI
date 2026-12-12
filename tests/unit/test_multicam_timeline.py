from __future__ import annotations

import hashlib
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from wedding_editor.analysis.multicam_timeline import (
    build_multicam_timeline,
    build_verified_multicam_xml,
    export_verified_multicam_xml,
)
from wedding_editor.analysis.sync_map import SYNC_MAP_SCHEMA
from wedding_editor.analysis.timeline_v3_xml_exporter import build_fcp7_xml_v3
from wedding_editor.core.errors import MediaError, WriteDeniedError


def _sync_map() -> dict:
    return {
        "schema": SYNC_MAP_SCHEMA,
        "status": "verified",
        "sequence_timebase": {"fps_num": 25, "fps_den": 1},
        "reference_camera": "CAM_A",
        "source_policy": "read_only",
        "automatic_timeline_alignment": False,
        "cameras": [
            {
                "camera_id": "CAM_A",
                "source": {"relative_path": "CAM_A/a.mp4", "size_bytes": 100, "sha256": "a" * 64},
                "offset_frames": 0,
                "drift_ppm": 0.0,
                "confidence_db": 20.0,
                "drift_status": "reference",
                "segments": [
                    {
                        "reference_start_frame": 0,
                        "offset_frames": 0,
                        "confidence_db": 20.0,
                        "status": "ok",
                    }
                ],
                "uncertain_ranges": [],
            },
            {
                "camera_id": "CAM_B",
                "source": {"relative_path": "CAM_B/b.mp4", "size_bytes": 200, "sha256": "b" * 64},
                "offset_frames": 12,
                "drift_ppm": 0.0,
                "confidence_db": 18.0,
                "drift_status": "estimated",
                "segments": [
                    {
                        "reference_start_frame": 0,
                        "offset_frames": 12,
                        "confidence_db": 18.0,
                        "status": "ok",
                    }
                ],
                "uncertain_ranges": [],
            },
        ],
    }


def _metadata() -> dict:
    return {
        "CAM_A": {
            "media_id": "media-a",
            "relative_path": "CAM_A/a.mp4",
            "duration_frames": 250,
            "fps_num": 25,
            "fps_den": 1,
        },
        "CAM_B": {
            "media_id": "media-b",
            "relative_path": "CAM_B/b.mp4",
            "duration_frames": 250,
            "fps_num": 25,
            "fps_den": 1,
        },
    }


def test_constant_offset_map_builds_multitrack_timeline_and_fcp7_xml(tmp_path) -> None:
    timeline, paths, manifest = build_multicam_timeline(
        _sync_map(), source_root=tmp_path, camera_metadata=_metadata()
    )
    assert len(timeline.tracks) == 2
    assert timeline.clips[0].record_in_frames == 0
    assert timeline.clips[1].record_in_frames == 12
    xml = build_fcp7_xml_v3(
        timeline, paths, media_manifest=manifest, sequence_name="Studio AI Multicam"
    )
    assert '<xmeml version="5">' in xml
    assert xml.count("<track>") == 2
    assert "<start>12</start>" in xml


def test_negative_offset_trims_candidate_source_in(tmp_path) -> None:
    payload = _sync_map()
    payload["cameras"][1]["offset_frames"] = -8
    payload["cameras"][1]["segments"][0]["offset_frames"] = -8
    timeline, _, _ = build_multicam_timeline(
        payload, source_root=tmp_path, camera_metadata=_metadata()
    )
    candidate = timeline.clips[1]
    assert candidate.source_in_frames == 8
    assert candidate.record_in_frames == 0
    assert candidate.record_out_frames == 242


def test_nonzero_clock_drift_is_rejected_until_retime_support_exists(tmp_path) -> None:
    payload = _sync_map()
    payload["cameras"][1]["drift_ppm"] = 25.0
    with pytest.raises(MediaError, match="non-zero clock drift"):
        build_multicam_timeline(payload, source_root=tmp_path, camera_metadata=_metadata())


def test_variable_segment_offset_is_rejected(tmp_path) -> None:
    payload = _sync_map()
    payload["cameras"][1]["segments"].append(
        {"reference_start_frame": 100, "offset_frames": 13, "confidence_db": 18.0, "status": "ok"}
    )
    with pytest.raises(MediaError, match="variable segment offsets"):
        build_multicam_timeline(payload, source_root=tmp_path, camera_metadata=_metadata())


def test_source_identity_path_mismatch_is_rejected(tmp_path) -> None:
    metadata = _metadata()
    metadata["CAM_B"]["relative_path"] = "CAM_B/other.mp4"
    with pytest.raises(MediaError, match="differs from verified source identity"):
        build_multicam_timeline(_sync_map(), source_root=tmp_path, camera_metadata=metadata)


def test_metadata_camera_set_must_match_sync_map(tmp_path) -> None:
    metadata = deepcopy(_metadata())
    metadata.pop("CAM_B")
    with pytest.raises(MediaError, match="camera set exactly"):
        build_multicam_timeline(_sync_map(), source_root=tmp_path, camera_metadata=metadata)


def test_verified_xml_rechecks_real_source_identity_read_only(tmp_path) -> None:
    payload = _sync_map()
    metadata = _metadata()
    (tmp_path / "CAM_A").mkdir()
    (tmp_path / "CAM_B").mkdir()
    source_a = tmp_path / "CAM_A" / "a.mp4"
    source_b = tmp_path / "CAM_B" / "b.mp4"
    source_a.write_bytes(b"synthetic-camera-a")
    source_b.write_bytes(b"synthetic-camera-b")
    for camera_id, source in (("CAM_A", source_a), ("CAM_B", source_b)):
        payload_camera = next(item for item in payload["cameras"] if item["camera_id"] == camera_id)
        payload_camera["source"]["size_bytes"] = source.stat().st_size
        payload_camera["source"]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()

    xml = build_verified_multicam_xml(
        payload,
        source_root=tmp_path,
        camera_metadata=metadata,
        sequence_name="Studio AI Verified Multicam",
    )
    assert '<xmeml version="5">' in xml
    assert "<start>12</start>" in xml
    assert source_a.read_bytes() == b"synthetic-camera-a"
    assert source_b.read_bytes() == b"synthetic-camera-b"


def test_verified_xml_rejects_changed_source_hash(tmp_path) -> None:
    payload = _sync_map()
    metadata = _metadata()
    (tmp_path / "CAM_A").mkdir()
    (tmp_path / "CAM_B").mkdir()
    (tmp_path / "CAM_A" / "a.mp4").write_bytes(b"not-the-expected-source")
    (tmp_path / "CAM_B" / "b.mp4").write_bytes(b"synthetic-camera-b")
    with pytest.raises(MediaError, match="Source identity changed"):
        build_verified_multicam_xml(
            payload,
            source_root=tmp_path,
            camera_metadata=metadata,
        )


def test_safe_xml_export_writes_only_under_output_root_without_overwrite(tmp_path) -> None:
    payload = _sync_map()
    metadata = _metadata()
    source_root = tmp_path / "sources"
    output_root = tmp_path / "exports"
    (source_root / "CAM_A").mkdir(parents=True)
    (source_root / "CAM_B").mkdir()
    sources = {
        "CAM_A": source_root / "CAM_A" / "a.mp4",
        "CAM_B": source_root / "CAM_B" / "b.mp4",
    }
    for camera_id, source in sources.items():
        source.write_bytes(f"synthetic-{camera_id}".encode())
        camera = next(item for item in payload["cameras"] if item["camera_id"] == camera_id)
        camera["source"]["size_bytes"] = source.stat().st_size
        camera["source"]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()

    result = export_verified_multicam_xml(
        payload,
        source_root=source_root,
        output_root=output_root,
        output_relative_path="multicam/test.xml",
        camera_metadata=metadata,
    )
    assert result == output_root / "multicam" / "test.xml"
    assert result.is_file()
    assert result.read_text(encoding="utf-8").startswith("<?xml")
    for source in sources.values():
        assert source.read_bytes().startswith(b"synthetic-")

    with pytest.raises(WriteDeniedError):
        export_verified_multicam_xml(
            payload,
            source_root=source_root,
            output_root=output_root,
            output_relative_path="multicam/test.xml",
            camera_metadata=metadata,
        )


def test_safe_xml_export_rejects_output_root_inside_source_root(tmp_path) -> None:
    source_root = tmp_path / "sources"
    source_root.mkdir()
    with pytest.raises(MediaError, match="separate directories"):
        export_verified_multicam_xml(
            _sync_map(),
            source_root=source_root,
            output_root=source_root / "exports",
            output_relative_path="test.xml",
            camera_metadata=_metadata(),
        )


def test_verified_handoff_package_contains_integrity_manifest_and_never_imports(tmp_path) -> None:
    import json

    from wedding_editor.analysis.multicam_timeline import export_verified_multicam_handoff

    payload = _sync_map()
    metadata = _metadata()
    source_root = tmp_path / "sources"
    output_root = tmp_path / "exports"
    (source_root / "CAM_A").mkdir(parents=True)
    (source_root / "CAM_B").mkdir()
    sources = {
        "CAM_A": source_root / "CAM_A" / "a.mp4",
        "CAM_B": source_root / "CAM_B" / "b.mp4",
    }
    original = {}
    for camera_id, source in sources.items():
        source.write_bytes(f"synthetic-{camera_id}".encode())
        original[camera_id] = source.read_bytes()
        camera = next(item for item in payload["cameras"] if item["camera_id"] == camera_id)
        camera["source"]["size_bytes"] = source.stat().st_size
        camera["source"]["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()

    result = export_verified_multicam_handoff(
        payload,
        source_root=source_root,
        output_root=output_root,
        package_relative_path="handoffs/run-001",
        camera_metadata=metadata,
    )
    assert result["xml"].is_file()
    assert result["manifest"].is_file()
    manifest = json.loads(result["manifest"].read_text(encoding="utf-8"))
    assert manifest["schema"] == "studio-ai-premiere-handoff/1"
    assert manifest["status"] == "ready_for_user_review"
    assert manifest["automatic_import"] is False
    assert manifest["import_requires_user_confirmation"] is True
    assert manifest["xml_sha256"] == hashlib.sha256(result["xml"].read_bytes()).hexdigest()
    assert len(manifest["media"]) == 2

    repository_root = Path(__file__).resolve().parents[2]
    xml_validation = subprocess.run(
        [
            sys.executable,
            str(repository_root / "tools" / "sync_validation" / "validate_fcp7_xml.py"),
            str(result["xml"]),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert xml_validation.returncode == 0, xml_validation.stdout + xml_validation.stderr
    manifest_validation = subprocess.run(
        [
            sys.executable,
            str(repository_root / "tools" / "sync_validation" / "validate_handoff_manifest.py"),
            str(result["manifest"]),
            "--output-root",
            str(output_root),
            "--source-root",
            str(source_root),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert manifest_validation.returncode == 0, (
        manifest_validation.stdout + manifest_validation.stderr
    )

    from wedding_editor.premiere_handoff import preflight_handoff_package
    receipt = preflight_handoff_package(
        result["manifest"], output_root=output_root, source_root=source_root
    )
    assert receipt["status"] == "PASS" and receipt["bridge_command_queued"] is False

    for camera_id, source in sources.items():
        assert source.read_bytes() == original[camera_id]

    with pytest.raises(WriteDeniedError):
        export_verified_multicam_handoff(
            payload,
            source_root=source_root,
            output_root=output_root,
            package_relative_path="handoffs/run-001",
            camera_metadata=metadata,
        )


def test_verified_handoff_rejects_output_nested_under_source(tmp_path) -> None:
    from wedding_editor.analysis.multicam_timeline import export_verified_multicam_handoff

    source_root = tmp_path / "sources"
    source_root.mkdir()
    with pytest.raises(MediaError, match="separate directories"):
        export_verified_multicam_handoff(
            _sync_map(),
            source_root=source_root,
            output_root=source_root / "exports",
            package_relative_path="handoff",
            camera_metadata=_metadata(),
        )
