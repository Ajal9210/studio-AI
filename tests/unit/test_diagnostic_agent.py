from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.diagnostics import agent


def test_report_has_privacy_contract_and_no_machine_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent, "_installed_adobe_versions", lambda: {
        "premiere_pro": ["25.0"], "media_encoder": ["25.0"]
    })
    monkeypatch.setattr(agent, "_running_adobe_processes", lambda: {
        "premiere_pro": True, "media_encoder": False
    })
    report = agent.collect_diagnostic_report()

    assert report["schema"] == "studio-ai-diagnostic/1"
    assert report["collection_mode"] == "local_read_only"
    assert all(value is False for value in report["privacy"].values())
    assert report["adobe"]["installed_versions"]["premiere_pro"] == ["25.0"]
    assert report["adobe"]["running"]["premiere_pro"] is True
    assert "hostname" not in report["system"]
    assert "username" not in report["system"]
    assert "paths" not in report


def test_write_report_creates_json_without_overwriting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent, "collect_diagnostic_report", lambda: {
        "schema": "studio-ai-diagnostic/1", "privacy": {"credentials_collected": False}
    })
    target = tmp_path / "reports" / "diagnostic.json"

    result = agent.write_diagnostic_report(target)

    assert result["schema"] == "studio-ai-diagnostic/1"
    assert json.loads(target.read_text(encoding="utf-8")) == result
    with pytest.raises(FileExistsError):
        agent.write_diagnostic_report(target)


def test_process_detection_is_disabled_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent.sys, "platform", "linux")
    assert agent._running_adobe_processes() == {
        "premiere_pro": False, "media_encoder": False
    }
