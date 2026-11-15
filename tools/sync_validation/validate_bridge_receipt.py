"""Independent schema checker for Studio AI Bridge review/confirmation receipts."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

SCHEMA = "studio-ai-bridge-receipt/1"
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def validate_receipt(payload: Any) -> dict[str, str | int | bool]:
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise ValueError("Unsupported Bridge receipt schema")
    receipt_id = payload.get("receipt_id")
    if not isinstance(receipt_id, str) or not _HEX32.fullmatch(receipt_id):
        raise ValueError("receipt_id must be a 32-character lowercase hex ID")
    for key in ("manifest_sha256", "xml_sha256"):
        value = payload.get(key)
        if not isinstance(value, str) or not _SHA256.fullmatch(value):
            raise ValueError(f"{key} must be a lowercase SHA-256 digest")
    count = payload.get("media_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 2:
        raise ValueError("media_count must be an integer of at least two")

    status = payload.get("status")
    if status == "ready_for_user_review":
        expected = {
            "confirmed": False,
            "import_authorized": False,
            "user_confirmation_required": True,
            "bridge_command_queued": False,
            "command_id": None,
        }
        for key, value in expected.items():
            if payload.get(key) is not value and payload.get(key) != value:
                raise ValueError(f"Review receipt has invalid {key}")
        if "command" in payload:
            raise ValueError("Review receipt must not contain an import command")
    elif status == "import_queued":
        if payload.get("confirmed") is not True:
            raise ValueError("Queued receipt must be explicitly confirmed")
        if payload.get("import_authorized") is not True:
            raise ValueError("Queued receipt must record import authorization")
        if payload.get("user_confirmation_required") is not True:
            raise ValueError("Confirmation audit flag must remain true")
        if payload.get("bridge_command_queued") is not True:
            raise ValueError("Queued receipt must record queued command")
        command_id = payload.get("command_id")
        command = payload.get("command")
        if not isinstance(command_id, str) or not _HEX32.fullmatch(command_id):
            raise ValueError("Queued receipt command_id is invalid")
        if not isinstance(command, dict) or command.get("id") != command_id:
            raise ValueError("Queued receipt command identity mismatch")
        if command.get("action") != "import_xml":
            raise ValueError("Queued receipt action must be import_xml")
        if command.get("receipt_id") != receipt_id:
            raise ValueError("Command does not reference this receipt")
        if command.get("user_confirmed") is not True:
            raise ValueError("Command lacks explicit user confirmation")
        if command.get("confirmation_required") is not False:
            raise ValueError("Command confirmation state is inconsistent")
        if not isinstance(command.get("path"), str) or not Path(command["path"]).is_absolute():
            raise ValueError("Queued command path must be absolute")
    else:
        raise ValueError("Unknown Bridge receipt status")

    return {
        "status": status,
        "receipt_id": receipt_id,
        "media_count": count,
        "import_authorized": payload["import_authorized"],
        "bridge_command_queued": payload["bridge_command_queued"],
    }


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        result = validate_receipt(json.loads(args.receipt.read_text(encoding="utf-8")))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Bridge receipt: FAIL: {exc}")
        return 1
    print("Bridge receipt: PASS")
    for key, value in result.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
