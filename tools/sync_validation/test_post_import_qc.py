from __future__ import annotations

import copy
import unittest

from validate_post_import_qc import QcReceiptError, validate_qc_receipt


def valid_receipt():
    checks = [
        {"check_id": check_id, "status": "pass", "expected": 2, "actual": 2}
        for check_id in (
            "sequence_fps", "video_track_count", "audio_track_count",
            "clip_count", "media_identity", "clip_durations", "clip_offsets",
        )
    ]
    return {
        "schema": "studio-ai-premiere-post-import-qc/1",
        "command_id": "1" * 32,
        "receipt_id": "2" * 32,
        "handoff_xml_sha256": "a" * 64,
        "checked_at": "2026-11-15T11:00:00+05:00",
        "status": "pass",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "auto_repair": False,
        "checks": checks,
    }


class PostImportQcTests(unittest.TestCase):
    def test_valid_read_only_qc_receipt_passes(self):
        self.assertIsNotNone(validate_qc_receipt(valid_receipt()))

    def test_missing_required_check_is_rejected(self):
        payload = valid_receipt()
        payload["checks"].pop()
        with self.assertRaisesRegex(QcReceiptError, "Missing required checks"):
            validate_qc_receipt(payload)

    def test_duplicate_check_is_rejected(self):
        payload = valid_receipt()
        payload["checks"][-1] = copy.deepcopy(payload["checks"][0])
        with self.assertRaisesRegex(QcReceiptError, "Duplicate"):
            validate_qc_receipt(payload)

    def test_fail_status_is_derived_from_failed_check(self):
        payload = valid_receipt()
        payload["checks"][0]["status"] = "fail"
        payload["status"] = "fail"
        validate_qc_receipt(payload)

    def test_warning_requires_review_status(self):
        payload = valid_receipt()
        payload["checks"][0]["status"] = "warn"
        payload["status"] = "review_required"
        validate_qc_receipt(payload)

    def test_inconsistent_summary_status_is_rejected(self):
        payload = valid_receipt()
        payload["checks"][0]["status"] = "warn"
        with self.assertRaisesRegex(QcReceiptError, "status must be review_required"):
            validate_qc_receipt(payload)

    def test_qc_cannot_claim_to_modify_project_or_source(self):
        for field in ("project_modified", "source_media_modified", "auto_repair"):
            payload = valid_receipt()
            payload[field] = True
            with self.subTest(field=field), self.assertRaises(QcReceiptError):
                validate_qc_receipt(payload)

    def test_invalid_binding_hash_is_rejected(self):
        payload = valid_receipt()
        payload["handoff_xml_sha256"] = "not-a-hash"
        with self.assertRaisesRegex(QcReceiptError, "SHA-256"):
            validate_qc_receipt(payload)


if __name__ == "__main__":
    unittest.main()
