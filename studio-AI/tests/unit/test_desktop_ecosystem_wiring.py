"""Unit tests for Desktop GUI services, CLI ecosystem wiring, and orchestration forwarding."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from typer.testing import CliRunner

from wedding_editor.cli import app
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.gui_services import (
    apply_or_rollback_update_service,
    format_license_summary,
    load_snapshot_from_file_service,
    record_creative_feedback_service,
    summarize_creative_memory_service,
)
from wedding_editor.licensing.models import BASE_FEATURE_SLOTS
from wedding_editor.updater.models import (
    SigningKeyPair,
    build_ed25519_key_entry,
    sign_payload_dict,
)


def test_gui_services_creative_memory_round_trip(tmp_path: Path) -> None:
    memory_path = tmp_path / "creative_memory.json"
    assert "hali bo'sh" in summarize_creative_memory_service(memory_path)

    res = record_creative_feedback_service(
        "wedding_cinematic",
        suggestion_kind="pacing_adjust",
        accepted=True,
        pacing_delta_seconds=0.5,
        note="Yaxshi tezlik",
        memory_path=memory_path,
    )
    assert res["accepted_count"] == 1
    assert res["rejected_count"] == 0
    assert memory_path.is_file()
    summary = summarize_creative_memory_service(memory_path)
    assert "wedding_cinematic" in summary
    assert "+1 / -0" in summary


def test_gui_services_load_snapshot_validates_output_scope(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = build_policy(sources=(source,), output_root=output)

    snap_file = output / "sequence_snapshot.json"
    snap_file.write_text(
        json.dumps(
            {
                "sequence_name": "Wedding Final",
                "tracks": [
                    {
                        "media_type": "VIDEO",
                        "index": 1,
                        "clips": [
                            {
                                "name": "original.mp4",
                                "media_path": "original.mp4",
                                "start_seconds": 0.0,
                                "end_seconds": 4.2,
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_snapshot_from_file_service(snap_file, policy=policy)
    assert loaded.sequence_name == "Wedding Final"
    assert len(loaded.tracks) == 1
    assert loaded.tracks[0].clips[0].end_seconds == 4.2


def test_gui_services_license_summary_mentions_slots_and_credits(tmp_path: Path) -> None:
    summary = format_license_summary(license_dir=tmp_path)
    assert f"Slotlar: {BASE_FEATURE_SLOTS}" in summary
    assert "AI kreditlari:" in summary


def test_gui_services_apply_and_rollback_update(tmp_path: Path) -> None:
    keys = SigningKeyPair.generate("k1")
    keys_file = tmp_path / "public_keys.json"
    keys_file.write_text(
        json.dumps({"keys": [build_ed25519_key_entry("k1", keys.public_key_pem)]}),
        encoding="utf-8",
    )
    staging = tmp_path / "staging"
    staging.mkdir()
    staged_pkg = staging / "plugin.bin"
    staged_pkg.write_bytes(b"new-version-bytes")
    new_sha = hashlib.sha256(b"new-version-bytes").hexdigest()

    target = tmp_path / "install" / "plugin.bin"
    target.parent.mkdir()
    target.write_bytes(b"old-version-bytes")

    cfg = AppConfig(project_root=tmp_path, source_roots=(tmp_path / "src",), output_root=staging)
    installed = apply_or_rollback_update_service(
        keys_file,
        staged_path=staged_pkg,
        target_file=target,
        expected_sha256=new_sha,
        config=cfg,
        staging_root=staging,
    )
    assert installed["action"] == "install"
    assert target.read_bytes() == b"new-version-bytes"

    rolled = apply_or_rollback_update_service(
        keys_file,
        rollback=True,
        config=cfg,
        staging_root=staging,
    )
    assert rolled["action"] == "rollback"
    assert target.read_bytes() == b"old-version-bytes"


def test_cli_memory_status_and_feedback(tmp_path: Path) -> None:
    runner = CliRunner()
    memory_file = tmp_path / "mem.json"

    res1 = runner.invoke(
        app,
        [
            "memory",
            "feedback",
            "--profile",
            "commercial_brand",
            "--suggestion",
            "cut_density",
            "--accepted",
            "--pacing-delta",
            "-0.5",
            "--memory-file",
            str(memory_file),
        ],
    )
    assert res1.exit_code == 0, res1.output
    assert "Xotira yangilandi" in res1.output

    res2 = runner.invoke(app, ["memory", "status", "--memory-file", str(memory_file)])
    assert res2.exit_code == 0, res2.output
    assert "commercial_brand" in res2.output


def test_cli_update_check_reads_signed_manifest(tmp_path: Path) -> None:
    runner = CliRunner()
    keys = SigningKeyPair.generate("k1")
    keys_file = tmp_path / "keys.json"
    keys_file.write_text(
        json.dumps({"keys": [build_ed25519_key_entry("k1", keys.public_key_pem)]}),
        encoding="utf-8",
    )
    manifest_payload = {
        "schema": "ai-editor-update-manifest/1",
        "key_id": "k1",
        "channel": "stable",
        "app_version": "9.9.9",
        "minimum_supported_version": "0.1.0",
        "released_at": "2026-12-10T00:00:00Z",
        "release_notes": "Studio AI 1.0",
        "components": [],
    }
    signed = sign_payload_dict(manifest_payload, private_key_pem=keys.private_key_pem)
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(signed), encoding="utf-8")

    res = runner.invoke(
        app,
        [
            "update",
            "check",
            "--manifest",
            str(manifest_file),
            "--public-keys",
            str(keys_file),
            "--staging-root",
            str(tmp_path / "staging"),
        ],
    )
    assert res.exit_code == 0, res.output
    assert "9.9.9" in res.output
