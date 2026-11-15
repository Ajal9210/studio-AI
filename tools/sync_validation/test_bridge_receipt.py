"""Synthetic receipt contract tests, independent of Premiere and source media."""
from __future__ import annotations

import unittest

from validate_bridge_receipt import SCHEMA, validate_receipt


def pending_receipt() -> dict[str, object]:
    return {
        "schema": SCHEMA,
        "receipt_id": "1" * 32,
        "status": "ready_for_user_review",
        "manifest_sha256": "a" * 64,
        "xml_sha256": "b" * 64,
        "media_count": 2,
        "confirmed": False,
        "import_authorized": False,
        "user_confirmation_required": True,
        "bridge_command_queued": False,
        "command_id": None,
    }


def queued_receipt() -> dict[str, object]:
    payload = pending_receipt()
    command_id = "2" * 32
    payload.update(
        {
            "status": "import_queued",
            "confirmed": True,
            "import_authorized": True,
            "bridge_command_queued": True,
            "command_id": command_id,
            "command": {
                "id": command_id,
                "action": "import_xml",
                "path": "C:/OUTPUT/timeline.xml",
                "receipt_id": "1" * 32,
                "user_confirmed": True,
                "confirmation_required": False,
            },
        }
    )
    return payload


class BridgeReceiptTests(unittest.TestCase):
    def test_pending_receipt_passes_without_import_authority(self) -> None:
        result = validate_receipt(pending_receipt())
        self.assertEqual(result["status"], "ready_for_user_review")
        self.assertFalse(result["import_authorized"])
        self.assertFalse(result["bridge_command_queued"])

    def test_confirmed_queued_receipt_passes(self) -> None:
        result = validate_receipt(queued_receipt())
        self.assertEqual(result["status"], "import_queued")
        self.assertTrue(result["import_authorized"])
        self.assertTrue(result["bridge_command_queued"])

    def test_pending_receipt_cannot_claim_import_authority(self) -> None:
        payload = pending_receipt()
        payload["import_authorized"] = True
        with self.assertRaisesRegex(ValueError, "import_authorized"):
            validate_receipt(payload)

    def test_pending_receipt_cannot_contain_command(self) -> None:
        payload = pending_receipt()
        payload["command"] = {"id": "2" * 32}
        with self.assertRaisesRegex(ValueError, "must not contain"):
            validate_receipt(payload)

    def test_queued_receipt_requires_matching_command_id(self) -> None:
        payload = queued_receipt()
        payload["command_id"] = "3" * 32
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            validate_receipt(payload)

    def test_queued_receipt_requires_confirmation(self) -> None:
        payload = queued_receipt()
        payload["command"]["user_confirmed"] = False  # type: ignore[index]
        with self.assertRaisesRegex(ValueError, "explicit user confirmation"):
            validate_receipt(payload)

    def test_invalid_media_count_is_rejected(self) -> None:
        payload = pending_receipt()
        payload["media_count"] = 1
        with self.assertRaisesRegex(ValueError, "at least two"):
            validate_receipt(payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
