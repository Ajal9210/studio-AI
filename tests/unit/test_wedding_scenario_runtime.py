from pathlib import Path

import pytest

from wedding_editor.wedding_scenario import (
    build_wedding_scene_review_plan,
    load_wedding_scenario,
)


def test_canonical_wedding_scenario_contains_twenty_ordered_scenes():
    scenario = load_wedding_scenario()
    assert len(scenario["scenes"]) == 20
    assert [scene["order"] for scene in scenario["scenes"]] == list(range(1, 21))


def test_review_plan_keeps_shots_unassigned_until_semantic_classifier_exists():
    scenario = load_wedding_scenario()
    plan = build_wedding_scene_review_plan(scenario, ["shot-1", "shot-2"])

    assert plan["classification_status"] == "pending_semantic_scene_classifier"
    assert plan["automatic_scene_assignment"] is False
    assert plan["unassigned_shot_ids"] == ["shot-1", "shot-2"]
    assert len(plan["scenes"]) == 20
    assert all(scene["assigned_shot_ids"] == [] for scene in plan["scenes"])


def test_review_plan_rejects_duplicate_shot_ids():
    scenario = load_wedding_scenario()
    with pytest.raises(ValueError, match="unique strings"):
        build_wedding_scene_review_plan(scenario, ["shot-1", "shot-1"])


def test_interview_and_congratulation_scenes_keep_speech_requirements():
    scenario = load_wedding_scenario()
    scenes = {scene["id"]: scene for scene in scenario["scenes"]}

    assert scenes["parents_interviews"]["speech"] == {
        "detect": True,
        "transcribe": True,
        "subtitles": True,
    }
    assert scenes["congratulations"]["speech"] == {
        "detect": True,
        "segment": True,
        "transcribe": True,
        "subtitles": True,
    }


def test_invalid_scenario_scene_count_is_rejected(tmp_path: Path):
    source = load_wedding_scenario()
    source["scenes"].pop()
    path = tmp_path / "invalid.yaml"
    import yaml

    path.write_text(yaml.safe_dump(source, allow_unicode=True), encoding="utf-8")
    with pytest.raises(Exception, match="20 ta sahna"):
        load_wedding_scenario(path)

def test_review_plan_rejects_unhashable_or_empty_shot_ids():
    scenario = load_wedding_scenario()
    for invalid_ids in ([["nested"]], [""], ["   "], None):
        with pytest.raises(ValueError, match="shot_ids"):
            build_wedding_scene_review_plan(scenario, invalid_ids)
