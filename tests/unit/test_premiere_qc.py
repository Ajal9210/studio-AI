from __future__ import annotations

import unittest

from wedding_editor.premiere_qc import PremiereQcError, bind_sequence_snapshot, validate_read_only_snapshot


def fixture():
    command = {"id": "1" * 32, "receipt_id": "2" * 32, "action": "import_xml"}
    receipt = {
        "receipt_id": "2" * 32, "command_id": "1" * 32,
        "status": "import_queued", "confirmed": True, "xml_sha256": "a" * 64,
    }
    clip = {
        "name": "Synthetic clip", "start_seconds": 0.0, "end_seconds": 4.0,
        "in_seconds": 0.0, "out_seconds": 4.0,
        "media_name": "synthetic.mp4", "media_path": "C:\\Synthetic\\SOURCE\\synthetic.mp4",
    }
    snapshot = {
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
    }
    return command, receipt, snapshot


class PremiereQcBindingTests(unittest.TestCase):
    def test_standalone_read_only_snapshot_validation(self):
        _, _, snapshot = fixture()
        result = validate_read_only_snapshot(snapshot)
        self.assertEqual(result["sequence"]["name"], "Synthetic sequence")
        self.assertEqual(result["video_tracks"][0]["clip_count"], 1)

    def test_standalone_snapshot_rejects_mutation_and_bad_tracks(self):
        _, _, snapshot = fixture()
        snapshot["project_modified"] = True
        with self.assertRaisesRegex(PremiereQcError, "not modified"):
            validate_read_only_snapshot(snapshot)
        _, _, snapshot = fixture()
        snapshot["video_tracks"][0]["clip_count"] = 2
        with self.assertRaisesRegex(PremiereQcError, "clip_count"):
            validate_read_only_snapshot(snapshot)

    def test_binds_snapshot_to_exact_completed_import(self):
        command, receipt, snapshot = fixture()
        result = bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)
        self.assertEqual(result["import_binding"]["command_id"], command["id"])
        self.assertEqual(result["import_binding"]["receipt_id"], receipt["receipt_id"])
        self.assertEqual(result["import_binding"]["handoff_xml_sha256"], "a" * 64)
        self.assertEqual(result["status"], "snapshot_valid")

    def test_receipt_command_mismatch_is_rejected(self):
        command, receipt, snapshot = fixture()
        receipt["command_id"] = "3" * 32
        with self.assertRaisesRegex(PremiereQcError, "do not match"):
            bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)

    def test_unconfirmed_receipt_is_rejected(self):
        command, receipt, snapshot = fixture()
        receipt["confirmed"] = False
        with self.assertRaisesRegex(PremiereQcError, "not confirmed"):
            bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)

    def test_mutable_or_unavailable_snapshot_is_rejected(self):
        for field, value in (("read_only", False), ("status", "unavailable"),
                             ("source_media_modified", True)):
            command, receipt, snapshot = fixture()
            snapshot[field] = value
            with self.subTest(field=field), self.assertRaises(PremiereQcError):
                bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)

    def test_incomplete_snapshot_requires_review(self):
        command, receipt, snapshot = fixture()
        snapshot["sequence"]["fps_estimate"] = None
        result = bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)
        self.assertEqual(result["status"], "review_required")

    def test_duplicate_track_indexes_and_invalid_clip_time_are_rejected(self):
        command, receipt, snapshot = fixture()
        snapshot["video_tracks"].append({"index": 0, "clip_count": 0, "clips": []})
        with self.assertRaisesRegex(PremiereQcError, "duplicate"):
            bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)
        command, receipt, snapshot = fixture()
        snapshot["video_tracks"][0]["clips"][0]["end_seconds"] = -1
        with self.assertRaises(PremiereQcError):
            bind_sequence_snapshot(command=command, receipt=receipt, snapshot=snapshot)


if __name__ == "__main__":
    unittest.main()
