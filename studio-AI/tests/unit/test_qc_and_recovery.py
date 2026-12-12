"""Tests for Phase 6 Quality Inspector and idempotent Checkpoint Recovery."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from wedding_editor.analysis.qc_inspector import inspect_delivery_qc
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem
from wedding_editor.core.policy import build_policy
from wedding_editor.orchestration import JobCheckpoint, JobState, StageResult, StageStatus
from wedding_editor.orchestration import recovery as recovery_mod
from wedding_editor.orchestration import resume_auto_job, save_checkpoint


def test_qc_inspector_passes_valid_delivery_and_blocks_missing_media(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"synthetic")
    edl = EDL(
        sequence=EDLSchema(),
        items=(
            TimelineItem(
                media_id="cam-a",
                src_in_frames=0,
                src_out_frames=50,
                rec_in_frames=0,
                rec_out_frames=50,
            ),
        ),
    )
    ok_report = inspect_delivery_qc(edl=edl, media_paths={"cam-a": clip})
    assert ok_report["status"] == "passed"
    assert ok_report["delivery_allowed"] is True

    blocked = inspect_delivery_qc(edl=edl, media_paths={"cam-a": tmp_path / "missing.mp4"})
    assert blocked["status"] == "blocked"
    assert blocked["delivery_allowed"] is False
    assert blocked["error_count"] == 1


def test_checkpoint_recovery_resumes_interrupted_job_and_blocks_tampered_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    index = output / "media_index.json"
    index.write_text('{"schema": "wedding-media-index/1"}', encoding="utf-8")
    digest = hashlib.sha256(index.read_bytes()).hexdigest()

    run_dir = output / "auto-edit-20260101-000001"
    run_dir.mkdir()
    xml_path = run_dir / "premiere_import.xml"
    xml_path.write_text("<xmeml/>", encoding="utf-8")

    cp_path = output / "interrupted_checkpoint.json"
    cp = JobCheckpoint(
        job_id=uuid4(),
        profile_id="motion_design",
        job_state=JobState.RECOVERING,
        completed_stage_ids=("preflight",),
        stage_results=(
            StageResult(
                module_id="preflight",
                status=StageStatus.COMPLETED,
                implementation_version="1.0.0",
            ),
        ),
        source_manifest_digest=digest,
        protection_policy_id="policy-1234",
    )
    save_checkpoint(cp_path, cp)

    monkeypatch.setattr(
        recovery_mod,
        "run_auto_pipeline",
        lambda *_a, **_k: {"premiere_xml": str(xml_path), "sync_status": "skipped_by_profile"},
    )
    config = AppConfig(source_roots=(source,), output_root=output)
    policy = build_policy(sources=(source,), output_root=output)

    report, restored = resume_auto_job(cp_path, index, config=config, policy=policy)
    assert report is not None
    assert restored.job_state is JobState.COMPLETED
    assert restored.job_id == cp.job_id

    monkeypatch.setattr(
        recovery_mod,
        "run_auto_pipeline",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("Should not re-run")),
    )
    _, second = resume_auto_job(cp_path, index, config=config, policy=policy)
    assert second.job_state is JobState.COMPLETED

    (run_dir / "auto_report.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    cp_reopen = JobCheckpoint(
        job_id=uuid4(),
        profile_id="motion_design",
        job_state=JobState.WAITING_FOR_USER,
        source_manifest_digest=digest,
        protection_policy_id="policy-1234",
    )
    bad_cp_path = output / "stale_checkpoint.json"
    save_checkpoint(bad_cp_path, cp_reopen)
    index.write_text('{"schema": "changed"}', encoding="utf-8")
    with pytest.raises(MediaError, match="o'zgargan"):
        resume_auto_job(bad_cp_path, index, config=config, policy=policy)
