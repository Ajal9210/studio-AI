from pathlib import Path

import yaml


SCENARIO_PATH = (
    Path(__file__).resolve().parents[2]
    / "configs"
    / "wedding_montage_scenario.yaml"
)


def load_scenario():
    return yaml.safe_load(SCENARIO_PATH.read_text(encoding="utf-8"))


def test_wedding_montage_scenario_has_exactly_twenty_ordered_scenes():
    scenario = load_scenario()
    scenes = scenario["scenes"]

    assert scenario["scenario_id"] == "wedding_20_scene_montage"
    assert len(scenes) == 20
    assert [scene["order"] for scene in scenes] == list(range(1, 21))
    assert len({scene["id"] for scene in scenes}) == 20


def test_wedding_speech_scenes_require_transcription_and_timed_subtitles():
    scenario = load_scenario()
    scenes = {scene["id"]: scene for scene in scenario["scenes"]}

    for scene_id in ("parents_interviews", "congratulations"):
        speech = scenes[scene_id]["speech"]
        assert speech["detect"] is True
        assert speech["transcribe"] is True
        assert speech["subtitles"] is True


def test_wedding_scenario_preserves_original_media_and_requires_final_approval():
    defaults = load_scenario()["defaults"]

    assert defaults["preserve_source_media"] is True
    assert defaults["never_delete_originals"] is True
    assert defaults["require_user_approval_before_final_render"] is True
