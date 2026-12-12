"""Load the approved 20-stage wedding scenario and build safe review plans.

Shot-boundary detection is not semantic wedding-scene classification. Until a
validated classifier is connected, every shot remains unassigned for review.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from wedding_editor.core.config import PROJECT_ROOT
from wedding_editor.core.errors import ConfigError

SCENARIO_PATH = PROJECT_ROOT / "configs" / "wedding_montage_scenario.yaml"
SCENARIO_ID = "wedding_20_scene_montage"


def load_wedding_scenario(path: Path = SCENARIO_PATH) -> dict[str, Any]:
    """Load and validate the canonical 20-stage wedding montage scenario."""
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError("Wedding montage ssenariysini o'qib bo'lmadi.", hint=str(exc)) from exc

    if not isinstance(payload, dict) or payload.get("scenario_id") != SCENARIO_ID:
        raise ConfigError("Wedding montage ssenariy identifikatori noto'g'ri.")
    scenes = payload.get("scenes")
    if not isinstance(scenes, list) or len(scenes) != 20:
        raise ConfigError("Wedding montage ssenariysi aynan 20 ta sahnadan iborat bo'lishi kerak.")

    seen: set[str] = set()
    for expected_order, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict):
            raise ConfigError("Wedding montage sahnasi obyekt bo'lishi kerak.")
        scene_id = scene.get("id")
        if (
            scene.get("order") != expected_order
            or not isinstance(scene_id, str)
            or not scene_id.strip()
            or scene_id in seen
            or not isinstance(scene.get("title"), str)
            or not isinstance(scene.get("purpose"), str)
        ):
            raise ConfigError(f"Wedding montage sahnasi {expected_order} validatsiyadan o'tmadi.")
        seen.add(scene_id)

    return payload


def build_wedding_scene_review_plan(
    scenario: dict[str, Any],
    shot_ids: list[str],
) -> dict[str, Any]:
    """Create a review board without fabricating semantic shot assignments."""
    if not isinstance(shot_ids, list) or any(
        not isinstance(item, str) or not item.strip() for item in shot_ids
    ):
        raise ValueError("shot_ids must contain non-empty strings.")
    if len(shot_ids) != len(set(shot_ids)):
        raise ValueError("shot_ids must contain unique strings.")
    if scenario.get("scenario_id") != SCENARIO_ID or len(scenario.get("scenes", [])) != 20:
        raise ValueError("scenario must be the validated 20-stage wedding scenario")

    return {
        "schema": "studio-ai-wedding-scene-review/1",
        "scenario_id": scenario["scenario_id"],
        "classification_status": "pending_semantic_scene_classifier",
        "automatic_scene_assignment": False,
        "manual_review_required": True,
        "unassigned_shot_ids": shot_ids,
        "scenes": [
            {
                "id": scene["id"],
                "order": scene["order"],
                "title": scene["title"],
                "purpose": scene["purpose"],
                "assigned_shot_ids": [],
                "speech": scene.get("speech"),
            }
            for scene in scenario["scenes"]
        ],
        "source_policy": "read_only",
        "original_media_modified": False,
    }
