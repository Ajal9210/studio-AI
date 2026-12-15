from __future__ import annotations

from pathlib import Path

import pytest

from wedding_editor.core.creative_profiles import (
    CreativeProfile,
    CreativeProfileError,
    build_timeline_template,
    load_profile_catalog,
)


def test_catalog_contains_all_eight_product_directions() -> None:
    catalog = load_profile_catalog()
    assert {profile.project_type for profile in catalog.profiles.values()} == {
        "wedding",
        "event",
        "commercial",
        "product",
        "social",
        "automotive",
        "motion_design",
        "custom",
    }
    assert catalog.get(catalog.default_profile).project_type == "wedding"


def test_profile_defaults_are_valid_for_each_project_type() -> None:
    catalog = load_profile_catalog()
    for project_type in (
        "wedding",
        "event",
        "commercial",
        "product",
        "social",
        "automotive",
        "motion_design",
        "custom",
    ):
        profile = catalog.default_for(project_type)
        assert profile.project_type == project_type
        assert profile.width > 0 and profile.height > 0
        assert profile.shot_max_seconds > profile.shot_min_seconds


def test_selected_profile_declares_only_its_required_analysis_modules() -> None:
    catalog = load_profile_catalog()
    social = catalog.get("social_reels")
    wedding = catalog.get("wedding_cinematic")
    assert social.analysis_modules == ("scene_detection", "quality_scoring")
    assert "camera_sync" not in social.analysis_modules
    assert "camera_sync" in wedding.analysis_modules


def test_vertical_social_profile_has_vertical_dimensions() -> None:
    profile = load_profile_catalog().get("social_reels")
    assert profile.aspect_ratio == "9:16"
    assert (profile.width, profile.height) == (1080, 1920)


def test_unknown_profile_is_rejected() -> None:
    with pytest.raises(CreativeProfileError, match="Unknown"):
        load_profile_catalog().get("not-a-profile")


def test_catalog_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(CreativeProfileError, match="Could not read"):
        load_profile_catalog(tmp_path / "missing.yaml")


def test_catalog_rejects_incomplete_or_invalid_catalogue(tmp_path: Path) -> None:
    path = tmp_path / "profiles.yaml"
    path.write_text(
        "version: 1\ndefault_profile: missing\nprofiles: {}\n",
        encoding="utf-8",
    )
    with pytest.raises(CreativeProfileError, match="failed validation"):
        load_profile_catalog(path)


def test_catalog_rejects_profile_key_mismatch(tmp_path: Path) -> None:
    path = tmp_path / "profiles.yaml"
    path.write_text(
        """version: 1
default_profile: wedding_cinematic
profiles:
  wrong_key:
    profile_id: wedding_cinematic
    name: Wedding Cinematic
    project_type: wedding
    description: A valid description for this profile.
    aspect_ratio: "16:9"
    width: 1920
    height: 1080
    shot_min_seconds: 2
    shot_max_seconds: 5
""",
        encoding="utf-8",
    )
    with pytest.raises(CreativeProfileError, match="failed validation"):
        load_profile_catalog(path)


def test_all_eight_profiles_resolve_to_concrete_v3_track_templates() -> None:
    catalog = load_profile_catalog()
    for profile in catalog.profiles.values():
        template = build_timeline_template(profile)
        video_tracks = [track for track in template.tracks if track.media_type == "VIDEO"]
        audio_tracks = [track for track in template.tracks if track.media_type == "AUDIO"]
        assert template.profile_id == profile.profile_id
        assert template.sequence.fps_num == profile.fps_num
        assert template.sequence.fps_den == profile.fps_den
        assert template.sequence.width == profile.width
        assert template.sequence.height == profile.height
        assert [track.index for track in video_tracks] == list(
            range(1, len(video_tracks) + 1)
        )
        assert [track.index for track in audio_tracks] == list(
            range(1, len(audio_tracks) + 1)
        )
        assert sum(track.role == "MAIN_VIDEO" for track in video_tracks) == 1
        if "camera_sync" in profile.analysis_modules:
            assert any(track.role == "ORIGINAL_AUDIO" for track in audio_tracks)
        if profile.music_sync:
            assert any(track.role == "MUSIC" for track in audio_tracks)
        assert template.analysis_modules == profile.analysis_modules
        assert template.quality_thresholds == profile.quality_thresholds
        assert template.transition == profile.transition
        assert template.transition_frames == profile.transition_frames


def test_wedding_profile_resolves_warm_color_and_original_audio_tracks() -> None:
    profile = load_profile_catalog().get("wedding_cinematic")
    template = build_timeline_template(profile)
    assert template.default_color_look.look_id == "warm_cinematic"
    assert template.default_color_look.temperature == 8.0
    assert any(track.role == "ORIGINAL_AUDIO" for track in template.tracks)
    assert any(track.role == "MUSIC" for track in template.tracks)


def test_social_profile_resolves_vertical_title_and_voiceover_tracks() -> None:
    profile = load_profile_catalog().get("social_reels")
    template = build_timeline_template(profile)
    assert (template.sequence.width, template.sequence.height) == (1080, 1920)
    assert any(track.role == "TITLE" for track in template.tracks)
    assert any(track.role == "VOICEOVER" for track in template.tracks)


def test_camera_sync_profile_requires_original_audio_track() -> None:
    payload = load_profile_catalog().get("wedding_cinematic").model_dump()
    payload["timeline_tracks"] = [
        role for role in payload["timeline_tracks"] if role != "ORIGINAL_AUDIO"
    ]
    with pytest.raises(ValueError, match="camera_sync requires"):
        CreativeProfile.model_validate(payload)


def test_beat_cut_profile_requires_music_sync() -> None:
    payload = load_profile_catalog().get("commercial_brand").model_dump()
    payload["music_sync"] = False
    payload["timeline_tracks"] = [
        role for role in payload["timeline_tracks"] if role != "MUSIC"
    ]
    with pytest.raises(ValueError, match="Beat-based cutting"):
        CreativeProfile.model_validate(payload)


def test_profile_rejects_duplicate_or_missing_main_video_tracks() -> None:
    payload = load_profile_catalog().get("custom_flexible").model_dump()
    payload["timeline_tracks"] = ["MAIN_VIDEO", "MAIN_VIDEO", "MUSIC"]
    with pytest.raises(ValueError, match="exactly one MAIN_VIDEO"):
        CreativeProfile.model_validate(payload)


def test_quality_thresholds_are_profile_specific_and_normalized() -> None:
    catalog = load_profile_catalog()
    event = catalog.get("event_documentary").quality_thresholds
    product = catalog.get("product_showcase").quality_thresholds
    automotive = catalog.get("automotive_dynamic").quality_thresholds

    assert event.selection_ratio > product.selection_ratio
    assert product.min_sharpness > event.min_sharpness
    assert automotive.weights.contrast > event.weights.contrast
    for profile in catalog.profiles.values():
        weights = profile.quality_thresholds.weights
        assert weights.sharpness + weights.exposure + weights.contrast == pytest.approx(1.0)



def test_catalog_uses_canonical_eight_profile_display_names() -> None:
    catalog = load_profile_catalog()
    assert {key: profile.name for key, profile in catalog.profiles.items()} == {
        "wedding_cinematic": "AI Wedding & Family",
        "event_documentary": "AI Events",
        "commercial_brand": "AI Commercial",
        "product_showcase": "AI Product",
        "social_reels": "AI Social Media",
        "automotive_dynamic": "AI Automotive",
        "motion_design": "AI Motion Design",
        "custom_flexible": "AI Custom",
    }
