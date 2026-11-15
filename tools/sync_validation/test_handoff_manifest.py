"""Synthetic tests for the read-only hand-off manifest checker."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from validate_handoff_manifest import SCHEMA, validate_manifest


class HandoffManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="studio-ai-handoff-test-")
        self.root = Path(self.temp.name) / "output"
        self.package = self.root / "package"
        self.package.mkdir(parents=True)
        self.xml = self.package / "timeline.xml"
        self.xml.write_bytes(b"<xmeml version='5'/>")
        digest = hashlib.sha256(self.xml.read_bytes()).hexdigest()
        self.payload = {
            "schema": SCHEMA,
            "status": "ready_for_user_review",
            "source_policy": "read_only",
            "automatic_import": False,
            "import_requires_user_confirmation": True,
            "xml_file": "timeline.xml",
            "xml_sha256": digest,
            "sync_map_sha256": "a" * 64,
            "media": [
                {"media_id": "a", "relative_path": "CAM_A/a.mp4", "size_bytes": 12, "sha256": "b" * 64},
                {"media_id": "b", "relative_path": "CAM_B/b.mp4", "size_bytes": 13, "sha256": "c" * 64},
            ],
        }
        self.manifest = self.package / "handoff.json"
        self.write()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write(self) -> None:
        self.manifest.write_text(json.dumps(self.payload), encoding="utf-8")

    def test_valid_package_passes_without_opening_sources(self) -> None:
        result = validate_manifest(self.manifest, self.root)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["media_count"], 2)
        self.assertEqual(result["xml_media_mapped"], -1)

    def test_xml_tampering_is_detected(self) -> None:
        self.xml.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            validate_manifest(self.manifest, self.root)

    def test_automatic_import_is_rejected(self) -> None:
        self.payload["automatic_import"] = True
        self.write()
        with self.assertRaisesRegex(ValueError, "explicit user confirmation"):
            validate_manifest(self.manifest, self.root)

    def test_path_traversal_is_rejected(self) -> None:
        self.payload["xml_file"] = "../outside.xml"
        self.write()
        with self.assertRaisesRegex(ValueError, "unsafe path"):
            validate_manifest(self.manifest, self.root)

    def test_duplicate_media_ids_are_rejected(self) -> None:
        self.payload["media"][1]["media_id"] = "a"
        self.write()
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_manifest(self.manifest, self.root)

    def test_manifest_outside_output_root_is_rejected(self) -> None:
        other = Path(self.temp.name) / "outside.json"
        other.write_text(self.manifest.read_text(encoding="utf-8"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "inside the configured OUTPUT"):
            validate_manifest(other, self.root)

    def test_xml_media_paths_must_match_manifest_identities(self) -> None:
        source = Path(self.temp.name) / "source"
        (source / "CAM_A").mkdir(parents=True)
        (source / "CAM_B").mkdir(parents=True)
        camera_a = source / "CAM_A" / "a.mp4"
        camera_b = source / "CAM_B" / "b.mp4"
        camera_a.write_bytes(b"synthetic-a")
        camera_b.write_bytes(b"synthetic-b")
        xml_text = (
            f'<xmeml version="5"><sequence><media><video><track>'
            f'<clipitem id="a"><file id="fa"><pathurl>{camera_a.as_uri()}</pathurl></file></clipitem>'
            f'</track><track><clipitem id="b"><file id="fb"><pathurl>{camera_b.as_uri()}</pathurl>'
            f'</file></clipitem></track></video></media></sequence></xmeml>'
        )
        self.xml.write_text(xml_text, encoding="utf-8")
        self.payload["xml_sha256"] = hashlib.sha256(self.xml.read_bytes()).hexdigest()
        self.write()
        result = validate_manifest(self.manifest, self.root, source)
        self.assertEqual(result["xml_media_mapped"], 2)

    def test_xml_media_path_not_in_manifest_is_rejected(self) -> None:
        source = Path(self.temp.name) / "source"
        source.mkdir()
        wrong_a = source / "wrong-a.mp4"
        wrong_b = source / "wrong-b.mp4"
        xml_text = (
            f'<xmeml version="5"><sequence><media><video><track>'
            f'<clipitem id="a"><file id="fa"><pathurl>{wrong_a.as_uri()}</pathurl></file></clipitem>'
            f'</track><track><clipitem id="b"><file id="fb"><pathurl>{wrong_b.as_uri()}</pathurl>'
            f'</file></clipitem></track></video></media></sequence></xmeml>'
        )
        self.xml.write_text(xml_text, encoding="utf-8")
        self.payload["xml_sha256"] = hashlib.sha256(self.xml.read_bytes()).hexdigest()
        self.write()
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            validate_manifest(self.manifest, self.root, source)


    def test_xml_path_identity_check_rejects_remote_uri(self) -> None:
        source = Path(self.temp.name) / "source"
        source.mkdir()
        xml_text = (
            '<xmeml version="5"><sequence><media><video><track>'
            '<clipitem id="a"><file id="fa"><pathurl>https://example.invalid/a.mp4</pathurl>'
            '</file></clipitem></track><track><clipitem id="b"><file id="fb">'
            '<pathurl>https://example.invalid/b.mp4</pathurl></file></clipitem></track>'
            '</video></media></sequence></xmeml>'
        )
        self.xml.write_text(xml_text, encoding="utf-8")
        self.payload["xml_sha256"] = hashlib.sha256(self.xml.read_bytes()).hexdigest()
        self.write()
        with self.assertRaisesRegex(ValueError, "local file URIs"):
            validate_manifest(self.manifest, self.root, source)

    def test_xml_path_identity_check_rejects_duplicate_manifest_paths(self) -> None:
        source = Path(self.temp.name) / "source"
        source.mkdir()
        self.payload["media"][1]["relative_path"] = self.payload["media"][0]["relative_path"]
        self.write()
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_manifest(self.manifest, self.root, source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
