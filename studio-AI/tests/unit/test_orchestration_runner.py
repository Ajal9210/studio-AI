"""Tests for the AI Core orchestration runner adapter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.orchestration import JobState, StageStatus, build_default_registry
from wedding_editor.orchestration import runner as orch_runner


def test_default_registry_resolves_deterministic_pipeline_order() -> None:
    registry = build_default_registry()
    specs = registry.resolve_order(("xml_export",))
    assert [spec.module_id for spec in specs] == [
        "preflight",
        "audio_sync",
        "scene_detection",
        "quality_scoring",
        "edl_plan",
        "xml_export",
    ]


def test_run_orchestrated_auto_writes_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    index = output / "media_index.json"
    index.write_text('{"schema": "wedding-media-index/1"}', encoding="utf-8")
    run_dir = output / "auto-edit-20260101-000000"
    run_dir.mkdir()
    xml_path = run_dir / "premiere_import.xml"
    xml_path.write_text("<xmeml/>", encoding="utf-8")

    monkeypatch.setattr(
        orch_runner,
        "run_auto_pipeline",
        lambda *_a, **_k: {"premiere_xml": str(xml_path), "sync_status": "skipped_by_profile"},
    )
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)
    report, checkpoint = orch_runner.run_orchestrated_auto(
        index, config=config, policy=policy, profile_id="social_reels"
    )
    assert report["premiere_xml"] == str(xml_path)
    assert checkpoint.job_state is JobState.COMPLETED
    sync_stage = next(r for r in checkpoint.stage_results if r.module_id == "audio_sync")
    assert sync_stage.status is StageStatus.SKIPPED
    saved = json.loads((run_dir / "orchestration_checkpoint.json").read_text(encoding="utf-8"))
    assert saved["job_state"] == "completed"
