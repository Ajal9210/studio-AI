"""Tests for the concrete AI Core adapter registry."""

from __future__ import annotations

import json
from pathlib import Path

from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.orchestration.adapters import create_default_registry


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
