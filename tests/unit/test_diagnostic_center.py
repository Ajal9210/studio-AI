from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.diagnostics import center


def _environment(premiere: bool = True, encoder: bool = True) -> dict:
    return {
        "schema": "studio-ai-diagnostic/1",
        "generated_at": "2026-11-17T00:00:00+00:00",
        "collection_mode": "local_read_only",
        "privacy": {
            "media_collected": False,
            "project_content_collected": False,
            "local_paths_collected": False,
            "filenames_collected": False,
            "credentials_collected": False,
            "process_command_lines_collected": False,
            "cloud_upload_performed": False,
        },
        "system": {"os": "Windows", "os_release": "11", "architecture": "AMD64", "python": "3.12"},
        "adobe": {
            "installed_versions": {
                "premiere_pro": ["25.0"] if premiere else [],
                "media_encoder": ["25.0"] if encoder else [],
            },
            "running": {"premiere_pro": False, "media_encoder": False},
        },
        "tools": {"ffmpeg_available": True, "ffprobe_available": True},
    }


def test_center_holds_until_integration_evidence_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(center, "collect_diagnostic_report", _environment)
    report = center.build_diagnostic_center_report()

    assert report["schema"] == "studio-ai-diagnostic-center/1"
    assert report["decision"] == "HOLD"
    assert report["summary"]["not_run"] == 10
    assert all(item["status"] != "PASS" for item in report["checks"] if item["status"] == "NOT_RUN")
    assert report["policy"]["not_run_counts_as_pass"] is False
    assert all(isinstance(item["required_for_next_stage"], bool) for item in report["checks"])
    assert {item["id"] for item in report["checks"]} >= {
        "ffmpeg_available", "ffprobe_available", "cloud_task_worker",
        "wedding_ai_desktop_flow", "wedding_semantic_classifier", "updater_recovery"
    }


def test_missing_required_adobe_app_blocks_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(center, "collect_diagnostic_report", lambda: _environment(encoder=False))
    report = center.build_diagnostic_center_report()

    assert report["decision"] == "BLOCKED"
    encoder_check = next(
        item for item in report["checks"] if item["id"] == "media_encoder_installed"
    )
    assert encoder_check["status"] == "FAIL"


def test_missing_optional_ffprobe_is_a_warning_not_a_block(monkeypatch: pytest.MonkeyPatch) -> None:
    environment = _environment()
    environment["tools"]["ffprobe_available"] = False
    monkeypatch.setattr(center, "collect_diagnostic_report", lambda: environment)
    report = center.build_diagnostic_center_report()

    probe_check = next(item for item in report["checks"] if item["id"] == "ffprobe_available")
    assert probe_check["status"] == "WARN"
    assert probe_check["required_for_next_stage"] is False
    assert report["decision"] == "HOLD"


def test_report_writer_never_overwrites(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(center, "collect_diagnostic_report", _environment)
    target = tmp_path / "nested" / "center.json"

    report = center.write_diagnostic_center_report(target)

    assert json.loads(target.read_text(encoding="utf-8")) == report
    with pytest.raises(FileExistsError):
        center.write_diagnostic_center_report(target)
