"""Decision-oriented diagnostic center for Studio AI.

The center never upgrades an unperformed integration test to PASS. It combines
local read-only evidence with explicit NOT_RUN checks and emits a conservative
release gate.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .agent import collect_diagnostic_report

_REQUIRED_LOCAL = ("premiere_pro", "media_encoder")
_UNVERIFIED_INTEGRATIONS = (
    ("bridge_health", "Premiere Bridge health"),
    ("desktop_agent_pairing", "Desktop Agent pairing"),
    ("cloud_auth", "Studio Cloud authentication"),
    ("cloud_task_worker", "Cloud task worker execution"),
    ("premiere_panel", "Premiere panel connection"),
    ("synthetic_project", "Synthetic Premiere project round-trip"),
    ("media_encoder_export", "Media Encoder synthetic export"),
    ("wedding_ai_desktop_flow", "Wedding AI Desktop workflow"),
    ("wedding_semantic_classifier", "Wedding semantic scene classifier"),
    ("updater_recovery", "Signed update and rollback"),
)


def build_diagnostic_center_report() -> dict[str, Any]:
    """Build a decision report without running destructive or interactive tests."""
    environment = collect_diagnostic_report()
    installed = environment["adobe"]["installed_versions"]
    checks: list[dict[str, Any]] = []

    for app in _REQUIRED_LOCAL:
        present = bool(installed.get(app))
        checks.append({
            "id": f"{app}_installed",
            "name": (
                "Premiere Pro installed" if app == "premiere_pro" else "Media Encoder installed"
            ),
            "status": "PASS" if present else "FAIL",
            "evidence": (
                ", ".join(installed.get(app, []))
                if present
                else "Installed application version not detected"
            ),
            "required_for_next_stage": True,
        })

    checks.append({
        "id": "ffmpeg_available",
        "name": "FFmpeg available",
        "status": "PASS" if environment["tools"]["ffmpeg_available"] else "WARN",
        "evidence": (
            "Executable detected"
            if environment["tools"]["ffmpeg_available"]
            else "Not found on PATH; optional for initial Adobe connection checks"
        ),
        "required_for_next_stage": False,
    })

    checks.append({
        "id": "ffprobe_available",
        "name": "FFprobe available",
        "status": "PASS" if environment["tools"].get("ffprobe_available", False) else "WARN",
        "evidence": (
            "Executable detected"
            if environment["tools"].get("ffprobe_available", False)
            else "Not found on PATH; optional for initial Adobe connection checks"
        ),
        "required_for_next_stage": False,
    })

    for check_id, name in _UNVERIFIED_INTEGRATIONS:
        checks.append({
            "id": check_id,
            "name": name,
            "status": "NOT_RUN",
            "evidence": (
                "Not yet connected or not yet verified; requires implementation evidence and "
                "a separate authorized integration test on the target Windows workstation"
            ),
            "required_for_next_stage": True,
        })

    statuses = {item["status"] for item in checks}
    if "FAIL" in statuses:
        decision = "BLOCKED"
        reason = "A required local prerequisite is missing."
    elif "NOT_RUN" in statuses:
        decision = "HOLD"
        reason = "Required integration checks have not yet been executed with evidence."
    else:
        decision = "GO"
        reason = "All required checks passed."

    return {
        "schema": "studio-ai-diagnostic-center/1",
        "decision": decision,
        "decision_reason": reason,
        "environment": environment,
        "checks": checks,
        "summary": {
            "pass": sum(item["status"] == "PASS" for item in checks),
            "warn": sum(item["status"] == "WARN" for item in checks),
            "fail": sum(item["status"] == "FAIL" for item in checks),
            "not_run": sum(item["status"] == "NOT_RUN" for item in checks),
            "total": len(checks),
        },
        "policy": {
            "pass_requires_evidence": True,
            "not_run_counts_as_pass": False,
            "original_media_accessed": False,
            "automatic_cloud_upload": False,
        },
    }


def write_diagnostic_center_report(output_path: Path) -> dict[str, Any]:
    """Write a new center report without overwriting an existing file."""
    target = output_path.expanduser()
    if target.exists():
        raise FileExistsError("Diagnostic report already exists; choose a new filename.")
    target.parent.mkdir(parents=True, exist_ok=True)
    report = build_diagnostic_center_report()
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
    return report
