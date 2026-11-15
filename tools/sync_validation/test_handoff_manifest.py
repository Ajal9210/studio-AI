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


if __name__ == "__main__":
    unittest.main(verbosity=2)
