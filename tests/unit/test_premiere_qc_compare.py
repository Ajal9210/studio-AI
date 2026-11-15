"""Synthetic-only tests for deterministic Premiere snapshot/XML comparison."""
from __future__ import annotations

import hashlib
import unittest
from pathlib import PureWindowsPath

from tools.sync_validation.validate_post_import_qc import validate_qc_receipt

from wedding_editor.premiere_qc_compare import compare_snapshot_to_handoff_xml


class SnapshotComparisonTests(unittest.TestCase):
    def fixture(self):
        media = PureWindowsPath("C:/Synthetic/SOURCE/camera-a.mp4")
        xml = (
            '<xmeml version="5"><sequence><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
            '<media><video><track><clipitem id="clip-a"><start>30</start><end>90</end>'
            '<in>0</in><out>60</out><file id="file-a"><pathurl>'
            + media.as_uri()
            + '</pathurl></file></clipitem></track></video></media></sequence></xmeml>'
        )
        snapshot = {
            "schema": "studio-ai-premiere-sequence-snapshot/1",
            "sequence": {"fps_estimate": 30.0},
            "video_tracks": [{"index": 0, "clip_count": 1, "clips": [{
                "start_seconds": 1.0, "end_seconds": 3.0,
                "in_seconds": 0.0, "out_seconds": 2.0,
                "media_path": str(media),
            }]}],
            "audio_tracks": [],
        }
        digest = hashlib.sha256(xml.encode()).hexdigest()
        return xml, snapshot, digest

    def compare(self, xml, snapshot, digest):
        return compare_snapshot_to_handoff_xml(
            xml_text=xml, snapshot=snapshot, command_id="1" * 32,
            receipt_id="2" * 32, xml_sha256=digest,
            checked_at="2026-11-15T12:00:00+00:00",
        )

    def test_exact_synthetic_match_passes(self):
        xml, snapshot, digest = self.fixture()
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(result["status"], "pass")
        self.assertTrue(all(item["status"] == "pass" for item in result["checks"]))

    def test_offset_mismatch_fails(self):
        xml, snapshot, digest = self.fixture()
        snapshot["video_tracks"][0]["clips"][0]["start_seconds"] = 2.0
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(result["status"], "fail")
        check = next(item for item in result["checks"] if item["check_id"] == "clip_offsets")
        self.assertEqual(check["status"], "fail")

    def test_media_identity_mismatch_fails(self):
        xml, snapshot, digest = self.fixture()
        snapshot["video_tracks"][0]["clips"][0]["media_path"] = "C:/Other/wrong.mp4"
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(result["status"], "fail")

    def test_missing_path_requires_review_not_pass(self):
        xml, snapshot, digest = self.fixture()
        snapshot["video_tracks"][0]["clips"][0]["media_path"] = None
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(result["status"], "review_required")

    def test_fps_mismatch_fails(self):
        xml, snapshot, digest = self.fixture()
        snapshot["sequence"]["fps_estimate"] = 25.0
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(result["status"], "fail")

    def test_generated_receipt_passes_independent_contract_validator(self):
        xml, snapshot, digest = self.fixture()
        result = self.compare(xml, snapshot, digest)
        self.assertEqual(validate_qc_receipt(result), result)


if __name__ == "__main__":
    unittest.main()
