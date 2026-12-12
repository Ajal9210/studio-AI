from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from wedding_editor.premiere_handoff import (
    PremiereHandoffPreflightError,
    preflight_handoff_package,
)


def _package(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "SOURCE"
    output = tmp_path / "OUTPUT"
    package = output / "handoff"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir(parents=True)
    package.mkdir(parents=True)
    a = source / "CAM_A" / "a.mp4"
    b = source / "CAM_B" / "b.mp4"
    # Synthetic path targets only. The preflight must not read their contents.
    a.write_bytes(b"synthetic-camera-a")
    b.write_bytes(b"synthetic-camera-b")
    xml = package / "timeline.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><media><video>'
        '<track><clipitem id="clip-a"><file id="file-a"><pathurl>'
        f"{a.as_uri()}</pathurl></file></clipitem></track>"
        '<track><clipitem id="clip-b"><file id="file-b"><pathurl>'
        f"{b.as_uri()}</pathurl></file></clipitem></track>"
        "</video></media></sequence></xmeml>",
        encoding="utf-8",
    )
    payload = {
        "schema": "studio-ai-premiere-handoff/1",
        "status": "ready_for_user_review",
        "source_policy": "read_only",
        "automatic_import": False,
        "import_requires_user_confirmation": True,
        "xml_file": "timeline.xml",
        "xml_sha256": hashlib.sha256(xml.read_bytes()).hexdigest(),
        "sync_map_sha256": "a" * 64,
        "media": [
            {
                "camera_id": "A",
                "media_id": "media-a",
                "relative_path": "CAM_A/a.mp4",
                "size_bytes": a.stat().st_size,
                "sha256": "b" * 64,
            },
            {
                "camera_id": "B",
                "media_id": "media-b",
                "relative_path": "CAM_B/b.mp4",
                "size_bytes": b.stat().st_size,
                "sha256": "c" * 64,
            },
        ],
    }
    manifest = package / "handoff.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    return source, output, manifest


def test_preflight_passes_without_authorizing_import(tmp_path: Path) -> None:
    source, output, manifest = _package(tmp_path)
    result = preflight_handoff_package(manifest, output_root=output, source_root=source)
    assert result["status"] == "PASS"
    assert result["media_count"] == result["xml_media_count"] == 2
    assert result["import_authorized"] is False
    assert result["user_confirmation_required"] is True
    assert result["bridge_command_queued"] is False
    assert result["source_media_opened"] is False


def test_preflight_rejects_xml_tampering(tmp_path: Path) -> None:
    source, output, manifest = _package(tmp_path)
    (manifest.parent / "timeline.xml").write_text("<tampered/>", encoding="utf-8")
    with pytest.raises(PremiereHandoffPreflightError, match="SHA-256"):
        preflight_handoff_package(manifest, output_root=output, source_root=source)


def test_preflight_rejects_automatic_import(tmp_path: Path) -> None:
    source, output, manifest = _package(tmp_path)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    payload["automatic_import"] = True
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(PremiereHandoffPreflightError, match="confirmation"):
        preflight_handoff_package(manifest, output_root=output, source_root=source)


def test_preflight_rejects_xml_path_not_in_manifest(tmp_path: Path) -> None:
    source, output, manifest = _package(tmp_path)
    xml = manifest.parent / "timeline.xml"
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    wrong = source / "not-listed.mp4"
    text = xml.read_text(encoding="utf-8").replace(
        (source / "CAM_A" / "a.mp4").as_uri(), wrong.as_uri()
    )
    xml.write_text(text, encoding="utf-8")
    payload["xml_sha256"] = hashlib.sha256(xml.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(PremiereHandoffPreflightError, match="absent from manifest"):
        preflight_handoff_package(manifest, output_root=output, source_root=source)


def test_preflight_rejects_manifest_outside_output(tmp_path: Path) -> None:
    source, output, manifest = _package(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(PremiereHandoffPreflightError, match="inside OUTPUT"):
        preflight_handoff_package(outside, output_root=output, source_root=source)


def test_preflight_rejects_overlapping_source_and_output(tmp_path: Path) -> None:
    _source, output, manifest = _package(tmp_path)
    with pytest.raises(PremiereHandoffPreflightError, match="separate"):
        preflight_handoff_package(manifest, output_root=output, source_root=output)
