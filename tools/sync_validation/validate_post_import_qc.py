"""Read-only validator for synthetic/observed Premiere post-import QC receipts."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "studio-ai-premiere-post-import-qc/1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ID32 = re.compile(r"^[a-f0-9]{32}$")
REQUIRED_CHECKS = {
    "sequence_fps",
    "video_track_count",
    "audio_track_count",
    "clip_count",
    "media_identity",
    "clip_durations",
    "clip_offsets",
}


class QcReceiptError(ValueError):
    pass


def validate_qc_receipt(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise QcReceiptError("Unsupported post-import QC receipt schema.")
    if not ID32.fullmatch(str(payload.get("command_id", ""))):
        raise QcReceiptError("command_id must be a 32-character hexadecimal ID.")
    if not ID32.fullmatch(str(payload.get("receipt_id", ""))):
        raise QcReceiptError("receipt_id must be a 32-character hexadecimal ID.")
    if not SHA256.fullmatch(str(payload.get("handoff_xml_sha256", ""))):
        raise QcReceiptError("handoff_xml_sha256 must be a SHA-256 digest.")
    if not isinstance(payload.get("checked_at"), str) or not payload["checked_at"].strip():
        raise QcReceiptError("checked_at is required.")
    if payload.get("read_only") is not True:
        raise QcReceiptError("QC must be explicitly read-only.")
    for field in ("project_modified", "source_media_modified", "auto_repair"):
        if payload.get(field) is not False:
            raise QcReceiptError(f"{field} must be false for non-destructive QC.")

    checks = payload.get("checks")
    if not isinstance(checks, list):
        raise QcReceiptError("checks must be a list.")
    by_id: dict[str, dict[str, Any]] = {}
    for check in checks:
        if not isinstance(check, dict):
            raise QcReceiptError("Each check must be an object.")
        check_id = check.get("check_id")
        status = check.get("status")
        if not isinstance(check_id, str) or check_id not in REQUIRED_CHECKS:
            raise QcReceiptError("Unknown or missing check_id.")
        if check_id in by_id:
            raise QcReceiptError(f"Duplicate check_id: {check_id}.")
        if not isinstance(status, str) or status not in {"pass", "warn", "fail"}:
            raise QcReceiptError(f"Invalid status for {check_id}.")
        if "expected" not in check or "actual" not in check:
            raise QcReceiptError(f"{check_id} requires expected and actual values.")
        by_id[check_id] = check

    missing = REQUIRED_CHECKS - by_id.keys()
    if missing:
        raise QcReceiptError("Missing required checks: " + ", ".join(sorted(missing)) + ".")

    statuses = {item["status"] for item in by_id.values()}
    expected_status = "fail" if "fail" in statuses else (
        "review_required" if "warn" in statuses else "pass"
    )
    if payload.get("status") != expected_status:
        raise QcReceiptError(
            f"status must be {expected_status} based on individual check results."
        )
    return payload


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Usage: validate_post_import_qc.py <qc-receipt.json>", file=sys.stderr)
        return 2
    try:
        payload = json.loads(Path(args[0]).read_text(encoding="utf-8"))
        validate_qc_receipt(payload)
    except (OSError, json.JSONDecodeError, QcReceiptError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print("PASS: non-destructive post-import QC receipt is valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
