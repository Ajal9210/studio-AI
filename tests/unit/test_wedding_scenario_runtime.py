from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from wedding_editor.wedding_scenario import (
    build_wedding_scene_review_plan,
    load_wedding_scenario,
)


def test_canonical_wedding_scenario_has_twenty_ordered_stages() -> None:
    scenario = load_wedding_scenario()
    assert len(scenario["scenes"]) == 20
    assert [scene["order"] for scene in scenario["scenes"]] == list(range(1, 21))
    assert len({scene["id"] for scene in scenario["scenes"]}) == 20


def test_interviews_and_congratulations_preserve_speech_subtitle_rules() -> None:
    scenario = load_wedding_scenario()
    scenes = {scene["id"]: scene for scene in scenario["scenes"]}
    assert scenes["parents_interviews"]["speech"] == {
        "detect": True, "transcribe": True, "subtitles": True
    }
    assert scenes["congratulations"]["speech"] == {
        "detect": True, "segment": True, "transcribe": True, "subtitles": True
    }


def test_review_plan_does_not_fabricate_semantic_shot_assignments() -> None:
    plan = build_wedding_scene_review_plan(load_wedding_scenario(), ["shot-1", "shot-2"])
    assert plan["classification_status"] == "pending_semantic_scene_classifier"
    assert plan["automatic_scene_assignment"] is False
    assert plan["unassigned_shot_ids"] == ["shot-1", "shot-2"]
    assert len(plan["scenes"]) == 20
    assert all(scene["assigned_shot_ids"] == [] for scene in plan["scenes"])
    assert plan["original_media_modified"] is False


def test_review_plan_rejects_duplicate_or_invalid_shot_ids() -> None:
    scenario = load_wedding_scenario()
    with pytest.raises(ValueError, match="unique strings"):
        build_wedding_scene_review_plan(scenario, ["shot-1", "shot-1"])
    for invalid in ([["nested"]], [""], ["   "], None):
        with pytest.raises(ValueError, match="shot_ids"):
            build_wedding_scene_review_plan(scenario, invalid)


def test_loader_rejects_scenario_with_missing_stage(tmp_path: Path) -> None:
    payload = load_wedding_scenario()
    payload["scenes"].pop()
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    with pytest.raises(Exception, match="20 ta sahna"):
        load_wedding_scenario(path)
