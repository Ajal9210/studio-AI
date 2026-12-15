"""Tests for the concrete AI Core adapter registry."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.orchestration.adapters import (
    AdapterSetupError,
    create_default_registry,
    restore_default_artifacts,
)
from wedding_editor.orchestration.contracts import (
    JobCheckpoint,
    JobRequest,
    JobState,
    StageResult,
    StageStatus,
)


def test_default_registry_exposes_only_real_local_pipeline_modules(tmp_path: Path) -> None:
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps({"schema": "wedding-media-index/1", "files": []}))
    registry = create_default_registry(config=AppConfig(), index_path=index_path)

    assert registry.module_ids == (
        "media_inventory",
        "scene_detection",
        "camera_sync",
        "quality_scoring",
        "creative_director",
        "editing_engine",
        "audio_engine",
        "quality_inspector",
    )


def test_default_registry_resolves_dependencies_in_execution_order(tmp_path: Path) -> None:
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps({"schema": "wedding-media-index/1", "files": []}))
    registry = create_default_registry(config=AppConfig(), index_path=index_path)

    ordered = registry.resolve_order(
        (
            "media_inventory",
            "scene_detection",
            "quality_scoring",
            "camera_sync",
            "creative_director",
            "editing_engine",
            "audio_engine",
            "quality_inspector",
        )
    )

    assert tuple(item.module_id for item in ordered) == (
        "media_inventory",
        "scene_detection",
        "quality_scoring",
        "camera_sync",
        "creative_director",
        "editing_engine",
        "audio_engine",
        "quality_inspector",
    )
    assert registry.get("camera_sync").spec.required is False


def test_profile_catalog_is_resolved_before_job_execution() -> None:
    catalog = load_profile_catalog()
    assert catalog.profiles
    assert catalog.default_profile in catalog.profiles



def test_restore_default_artifacts_rebuilds_media_inventory(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    (source / "CAM_A").mkdir(parents=True)
    output.mkdir()
    source_file = source / "CAM_A" / "clip.mp4"
    source_file.write_bytes(b"synthetic-source")
    source_stat = source_file.stat()
    index_path = output / "index.json"
    index_path.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(source),
                "files": [
                    {
                        "id": "camera-a-001",
                        "relative_path": "CAM_A/clip.mp4",
                        "extension": ".mp4",
                        "duration_seconds": 10.0,
                        "size_bytes": source_stat.st_size,
                        "mtime_ns": source_stat.st_mtime_ns,
                        "streams": [
                            {
                                "codec_type": "video",
                                "avg_frame_rate": "25/1",
                                "duration": "10.0",
                                "nb_frames": "250",
                                "width": 1920,
                                "height": 1080,
                            },
                            {"codec_type": "audio", "sample_rate": "48000", "channels": 2},
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    writer = SafeWriter(output)
    request = JobRequest(
        job_id="a45c3c54-8e5c-4c8b-a824-ec2f8d95a9a7",
        source_root=source,
        output_root=output,
        profile_id="wedding_cinematic",
    )
    stage = StageResult(
        module_id="media_inventory",
        status=StageStatus.COMPLETED,
        output_refs=("media_inventory.json",),
        implementation_version="test",
    )
    checkpoint = JobCheckpoint(
        job_id=request.job_id,
        profile_id=request.profile_id,
        job_state=JobState.CANCELLED,
        completed_stage_ids=("media_inventory",),
        stage_results=(stage,),
        source_manifest_digest="a" * 64,
        protection_policy_id=policy.policy_id,
    )

    restored = restore_default_artifacts(
        request=request,
        checkpoint=checkpoint,
        index_path=index_path,
        policy=policy,
        writer=writer,
    )

    assert restored["source_root"] == source
    assert restored["video_records"][0]["id"] == "camera-a-001"
    assert restored["media_files"][0].id == "camera-a-001"

    source_file.write_bytes(b"changed-source-size")
    with pytest.raises(AdapterSetupError, match="file size changed"):
        restore_default_artifacts(
            request=request,
            checkpoint=checkpoint,
            index_path=index_path,
            policy=policy,
            writer=writer,
        )
