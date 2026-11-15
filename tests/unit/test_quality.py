from __future__ import annotations

import numpy as np
import pytest

from wedding_editor.analysis.quality import score_frame, select_quality_scores
from wedding_editor.core.creative_profiles import QualityThresholds, QualityWeights
from wedding_editor.core.errors import MediaError


def test_score_frame_returns_normalized_metrics() -> None:
    rng = np.random.default_rng(1234)
    frame = rng.integers(20, 230, size=(180, 320, 3), dtype=np.uint8)
    result = score_frame(frame)
    assert set(result) == {"sharpness", "exposure", "contrast", "brightness", "total"}
    for key in ("sharpness", "exposure", "contrast", "total"):
        assert 0.0 <= result[key] <= 1.0


def test_score_frame_prefers_detail_to_flat_frame() -> None:
    flat = np.full((120, 160, 3), 128, dtype=np.uint8)
    rng = np.random.default_rng(9)
    detailed = rng.integers(0, 256, size=(120, 160, 3), dtype=np.uint8)
    assert score_frame(detailed)["sharpness"] > score_frame(flat)["sharpness"]


@pytest.mark.parametrize(
    "frame",
    [
        np.zeros((0, 0, 3), dtype=np.uint8),
        np.zeros((10, 10), dtype=np.uint8),
        np.zeros((10, 10, 4), dtype=np.uint8),
    ],
)
def test_score_frame_rejects_invalid_shape(frame: np.ndarray) -> None:
    with pytest.raises(ValueError, match="BGR frame"):
        score_frame(frame)



def test_score_frame_uses_profile_metric_weights() -> None:
    rng = np.random.default_rng(42)
    frame = rng.integers(0, 256, size=(100, 160, 3), dtype=np.uint8)
    weights = QualityWeights(sharpness=1.0, exposure=0.0, contrast=0.0)
    result = score_frame(frame, weights=weights)
    assert result["total"] == result["sharpness"]


def test_quality_selection_applies_metric_floors_and_profile_ratio() -> None:
    scores = [
        {
            "shot_id": "shot-b",
            "sharpness": 0.7,
            "exposure": 0.8,
            "contrast": 0.6,
            "total": 0.72,
        },
        {
            "shot_id": "shot-a",
            "sharpness": 0.9,
            "exposure": 0.8,
            "contrast": 0.7,
            "total": 0.84,
        },
        {
            "shot_id": "shot-c",
            "sharpness": 0.2,
            "exposure": 0.9,
            "contrast": 0.8,
            "total": 0.55,
        },
        {
            "shot_id": "shot-d",
            "sharpness": 0.8,
            "exposure": 0.2,
            "contrast": 0.7,
            "total": 0.50,
        },
    ]
    thresholds = QualityThresholds(
        min_total_score=0.5,
        min_sharpness=0.4,
        min_exposure=0.3,
        min_contrast=0.2,
        selection_ratio=0.5,
    )

    report = select_quality_scores(scores, thresholds, profile_id="product_showcase")

    assert report["quality_profile_id"] == "product_showcase"
    assert report["eligible_count"] == 2
    assert report["threshold_rejected_count"] == 2
    assert report["selected_count"] == 1
    assert report["selected_shot_ids"] == ["shot-a"]


def test_quality_selection_preserves_input_order_after_ranking() -> None:
    scores = [
        {"shot_id": "second", "sharpness": 0.8, "exposure": 0.8, "contrast": 0.8, "total": 0.8},
        {"shot_id": "first", "sharpness": 0.9, "exposure": 0.9, "contrast": 0.9, "total": 0.9},
    ]
    thresholds = QualityThresholds(selection_ratio=1.0)
    report = select_quality_scores(scores, thresholds)
    assert report["selected_shot_ids"] == ["second", "first"]


def test_quality_selection_fails_when_no_shot_meets_profile_floors() -> None:
    scores = [
        {"shot_id": "bad", "sharpness": 0.1, "exposure": 0.1, "contrast": 0.1, "total": 0.1}
    ]
    thresholds = QualityThresholds(min_total_score=0.5)
    with pytest.raises(MediaError, match="No shots meet"):
        select_quality_scores(scores, thresholds, profile_id="commercial_brand")


def test_quality_selection_rejects_duplicate_shot_ids() -> None:
    scores = [
        {"shot_id": "duplicate", "sharpness": 0.5, "exposure": 0.5, "contrast": 0.5, "total": 0.5},
        {"shot_id": "duplicate", "sharpness": 0.6, "exposure": 0.6, "contrast": 0.6, "total": 0.6},
    ]
    with pytest.raises(MediaError, match="duplicate shot ID"):
        select_quality_scores(scores, QualityThresholds())


def test_quality_weights_must_sum_to_one() -> None:
    with pytest.raises(ValueError, match=r"sum to 1\.0"):
        QualityWeights(sharpness=0.5, exposure=0.3, contrast=0.3)
