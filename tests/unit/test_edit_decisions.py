from __future__ import annotations

import pytest

from wedding_editor.analysis.edit_decisions import build_edit_decisions
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import Shot, ShotScore


def _profile(*, minimum: float = 1.0, maximum: float = 5.0) -> CreativeProfile:
    return CreativeProfile(
        profile_id="test-wedding",
        name="Test Wedding",
        project_type="wedding",
        description="Synthetic profile for unit tests.",
        width=1920,
        height=1080,
        shot_min_seconds=minimum,
        shot_max_seconds=maximum,
        cut_on="manual",
        transition="cut",
        transition_frames=0,
    )


def _document() -> ShotsDocument:
    return ShotsDocument(
        media_id="media-a",
        relative_path="synthetic/media-a.mp4",
        fps_num=25,
        fps_den=1,
        duration_frames=150,
        width=1920,
        height=1080,
        detector={"name": "synthetic", "params": {}},
        library={"test": "synthetic"},
        shots=(
            Shot(id="shot-1", media_id="media-a", start_frame=0, end_frame=50),
            Shot(id="shot-2", media_id="media-a", start_frame=50, end_frame=75),
            Shot(id="shot-3", media_id="media-a", start_frame=75, end_frame=150),
        ),
    )


def _score(shot_id: str, total: float) -> ShotScore:
    return ShotScore(
        shot_id=shot_id,
        sharpness=total,
        exposure=total,
        stability=total,
        face_ratio=0.0,
        total=total,
    )


def test_selects_quality_shots_and_preserves_chronology() -> None:
    result = build_edit_decisions(
        (_document(),),
        {
            "shot-1": _score("shot-1", 0.8),
            "shot-2": _score("shot-2", 0.9),
            "shot-3": _score("shot-3", 0.2),
        },
        _profile(minimum=1.1),
        minimum_quality=0.5,
    )
    assert [item.shot_id for item in result.decisions if item.selected] == ["shot-1"]
    assert [item.media_id for item in result.edl.items] == ["media-a"]
    assert result.decisions[1].reason == "shorter_than_profile_minimum"
    assert result.decisions[2].reason == "below_minimum_quality"


def test_missing_scores_are_excluded_and_reported() -> None:
    result = build_edit_decisions(
        (_document(),),
        {"shot-1": _score("shot-1", 0.8)},
        _profile(),
    )
    assert result.decisions[1].reason == "missing_quality_score"


def test_long_shot_is_kept_but_flagged_for_review() -> None:
    result = build_edit_decisions(
        (_document(),),
        {"shot-1": _score("shot-1", 0.8), "shot-3": _score("shot-3", 0.8)},
        _profile(maximum=2.0),
    )
    assert result.decisions[2].selected is True
    assert result.decisions[2].reason == "selected_long_shot_review_recommended"


@pytest.mark.parametrize("threshold", [-0.1, 1.1])
def test_invalid_quality_threshold_is_rejected(threshold: float) -> None:
    with pytest.raises(MediaError, match="between 0 and 1"):
        build_edit_decisions((_document(),), {}, _profile(), minimum_quality=threshold)



def test_float_scores_apply_profile_pacing_and_quality_eligibility() -> None:
    result = build_edit_decisions(
        (_document(),),
        {"shot-1": 0.8, "shot-2": 0.9, "shot-3": 0.95},
        _profile(minimum=1.1),
        minimum_quality=0.0,
        eligible_shot_ids={"shot-1", "shot-2"},
    )
    assert [item.shot_id for item in result.decisions if item.selected] == ["shot-1"]
    assert result.decisions[1].reason == "shorter_than_profile_minimum"
    assert result.decisions[2].reason == "below_quality_threshold"


@pytest.mark.parametrize("score", [True, -0.1, 1.1, float("nan")])
def test_invalid_float_scores_are_rejected(score: float) -> None:
    with pytest.raises(MediaError, match="between 0 and 1"):
        build_edit_decisions(
            (_document(),),
            {"shot-1": score},
            _profile(),
        )


def test_no_qualifying_shots_is_rejected() -> None:
    with pytest.raises(MediaError, match="No shots passed"):
        build_edit_decisions(
            (_document(),),
            {"shot-1": _score("shot-1", 0.1)},
            _profile(),
        )


def test_mismatched_score_identity_is_rejected() -> None:
    with pytest.raises(MediaError, match="does not match"):
        build_edit_decisions(
            (_document(),),
            {"shot-1": _score("another-shot", 0.9)},
            _profile(),
        )

