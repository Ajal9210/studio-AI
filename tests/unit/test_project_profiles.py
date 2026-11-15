from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.policy import build_policy
from wedding_editor.gui import _project_rows, create_project


def _setup(tmp_path: Path) -> tuple[AppConfig, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    original = source / "untouched.mp4"
    original.write_bytes(b"synthetic-source-only")
    config = AppConfig(source_roots=(source,), output_root=output)
    return config, original


def test_create_project_persists_selected_profile_without_touching_source(
    tmp_path: Path,
) -> None:
    config, original = _setup(tmp_path)
    before = original.read_bytes()
    profile = load_profile_catalog().get("social_reels")

    folder, payload = create_project(
        config,
        "Product launch reels",
        project_type=profile.project_type,
        profile_id=profile.profile_id,
        now=datetime(2026, 11, 14, 10, 30),
    )

    assert payload["schema"] == "ai-editor-project/1"
    assert payload["project_type"] == "social"
    assert payload["profile_id"] == "social_reels"
    assert payload["profile_name"] == "Social Reels"
    assert json.loads((folder / "project.json").read_text(encoding="utf-8")) == payload
    assert original.read_bytes() == before


def test_create_project_uses_default_profile_for_project_type(tmp_path: Path) -> None:
    config, _ = _setup(tmp_path)
    _, payload = create_project(config, "Avtomobil roligi", project_type="automotive")
    assert payload["profile_id"] == "automotive_dynamic"
    assert payload["project_type"] == "automotive"


def test_create_project_rejects_profile_from_another_project_type(
    tmp_path: Path,
) -> None:
    config, _ = _setup(tmp_path)
    with pytest.raises(ValueError, match="mos emas"):
        create_project(
            config,
            "Noto'g'ri profil",
            project_type="wedding",
            profile_id="social_reels",
        )
    assert list(config.output_root.iterdir()) == []


def test_project_browser_keeps_reading_legacy_wedding_projects(tmp_path: Path) -> None:
    config, _ = _setup(tmp_path)
    folder = config.output_root / "project-legacy"
    folder.mkdir()
    (folder / "project.json").write_text(
        json.dumps(
            {
                "schema": "wedding-project/1",
                "project_id": folder.name,
                "title": "Old wedding project",
                "created_at": "2025-01-01T12:00:00",
                "status": "new",
            }
        ),
        encoding="utf-8",
    )
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    rows = _project_rows(policy)
    assert len(rows) == 1
    assert rows[0][1]["schema"] == "wedding-project/1"


def test_create_project_supports_motion_design_profile_and_preserves_source(
    tmp_path: Path,
) -> None:
    config, original = _setup(tmp_path)
    before = original.read_bytes()

    folder, payload = create_project(
        config,
        "Animated title package",
        project_type="motion_design",
        profile_id="motion_design",
        now=datetime(2026, 11, 16, 10, 30),
    )

    assert payload["project_type"] == "motion_design"
    assert payload["profile_id"] == "motion_design"
    assert json.loads((folder / "project.json").read_text(encoding="utf-8")) == payload
    assert original.read_bytes() == before
