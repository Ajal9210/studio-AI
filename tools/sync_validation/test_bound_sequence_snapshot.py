from __future__ import annotations

import copy
import unittest

from validate_bound_sequence_snapshot import SnapshotError, validate_bound_snapshot


def valid_payload():
    clip = {
        "name": "Synthetic shot", "start_seconds": 0.0, "end_seconds": 5.0,
        "in_seconds": 0.0, "out_seconds": 5.0, "media_name": "camera-a.mp4",
        "media_path": "C:\\Synthetic\\SOURCE\\camera-a.mp4",
    }
    return {
        "schema": "studio-ai-premiere-bound-sequence-snapshot/1",
        "import_binding": {
            "state": "completed", "command_id": "1" * 32,
            "receipt_id": "2" * 32, "handoff_xml_sha256": "a" * 64,
        },
        "snapshot": {
            "schema": "studio-ai-premiere-sequence-snapshot/1",
            "status": "read", "read_only": True,
            "project_modified": False, "source_media_modified": False,
            "sequence": {
                "name": "Synthetic sequence", "sequence_id": "seq-1",
                "timebase_ticks": "8467200000", "fps_estimate": 30.0,
                "frame_width": "1920", "frame_height": "1080",
            },
            "video_tracks": [{"index": 0, "clip_count": 1, "clips": [clip]}],
            "audio_tracks": [{"index": 0, "clip_count": 0, "clips": []}],
        },
    }


class BoundSequenceSnapshotTests(unittest.TestCase):
    def test_valid_snapshot_is_bound_to_completed_import(self):
        result = validate_bound_snapshot(valid_payload())
        self.assertEqual(result["status"], "snapshot_valid")
        self.assertEqual(result["video_clip_count"], 1)

    def test_pending_or_unknown_import_is_rejected(self):
        payload = valid_payload()
        payload["import_binding"]["state"] = "import_queued"
        with self.assertRaisesRegex(SnapshotError, "completed"):
            validate_bound_snapshot(payload)

    def test_missing_or_malformed_binding_ids_are_rejected(self):
        for key, value in (("command_id", None), ("receipt_id", "z" * 32),
                           ("handoff_xml_sha256", "bad")):
            payload = valid_payload()
            payload["import_binding"][key] = value
            with self.subTest(key=key), self.assertRaises(SnapshotError):
                validate_bound_snapshot(payload)

    def test_unavailable_or_error_snapshot_is_not_a_pass(self):
        for status in ("unavailable", "error"):
            payload = valid_payload()
            payload["snapshot"]["status"] = status
            with self.subTest(status=status), self.assertRaisesRegex(SnapshotError, "readable"):
                validate_bound_snapshot(payload)

    def test_partial_metadata_is_review_required_not_pass(self):
        payload = valid_payload()
        payload["snapshot"]["sequence"]["fps_estimate"] = None
        payload["snapshot"]["video_tracks"][0]["clips"][0]["media_path"] = None
        result = validate_bound_snapshot(payload)
        self.assertEqual(result["status"], "review_required")
        self.assertTrue(result["incomplete_metadata"])

    def test_null_optional_sequence_fields_are_supported(self):
        payload = valid_payload()
        payload["snapshot"]["sequence"].update({
            "name": None, "sequence_id": None, "timebase_ticks": None,
            "frame_width": None, "frame_height": None,
        })
        result = validate_bound_snapshot(payload)
        self.assertEqual(result["status"], "review_required")

    def test_duplicate_track_indexes_are_rejected_per_media_type(self):
        payload = valid_payload()
        payload["snapshot"]["video_tracks"].append(
            {"index": 0, "clip_count": 0, "clips": []}
        )
        with self.assertRaisesRegex(SnapshotError, "Duplicate video track index"):
            validate_bound_snapshot(payload)

    def test_clip_count_mismatch_is_rejected(self):
        payload = valid_payload()
        payload["snapshot"]["video_tracks"][0]["clip_count"] = 2
        with self.assertRaisesRegex(SnapshotError, "clip_count"):
            validate_bound_snapshot(payload)

    def test_invalid_clip_durations_are_rejected(self):
        for field, value in (("start_seconds", -1), ("end_seconds", float("nan")),
                             ("end_seconds", -0.5)):
            payload = valid_payload()
            payload["snapshot"]["video_tracks"][0]["clips"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(SnapshotError):
                validate_bound_snapshot(payload)

    def test_reversed_source_in_out_is_rejected(self):
        payload = valid_payload()
        payload["snapshot"]["video_tracks"][0]["clips"][0]["out_seconds"] = -1
        with self.assertRaises(SnapshotError):
            validate_bound_snapshot(payload)

    def test_media_path_must_be_null_or_text(self):
        payload = valid_payload()
        payload["snapshot"]["video_tracks"][0]["clips"][0]["media_path"] = {"path": "x"}
        with self.assertRaisesRegex(SnapshotError, "media_path"):
            validate_bound_snapshot(payload)

    def test_project_or_source_mutation_claim_is_rejected(self):
        for field in ("project_modified", "source_media_modified"):
            payload = valid_payload()
            payload["snapshot"][field] = True
            with self.subTest(field=field), self.assertRaises(SnapshotError):
                validate_bound_snapshot(payload)

    def test_track_read_error_requires_review(self):
        payload = valid_payload()
        payload["snapshot"]["video_tracks"][0]["read_error"] = "synthetic read failure"
        result = validate_bound_snapshot(payload)
        self.assertEqual(result["status"], "review_required")


if __name__ == "__main__":
    unittest.main()
