"""Deterministic visual quality scoring and conservative shot selection."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from wedding_editor.core.creative_profiles import (
    CreativeProfile,
    QualityThresholds,
    QualityWeights,
)
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.source_reader import SourceReader

from .shots_io import ShotsDocument


def score_frame(
    frame: NDArray[np.uint8],
    *,
    weights: QualityWeights | None = None,
) -> dict[str, float]:
    """Score sharpness, exposure and contrast using a decoded BGR frame."""
    if frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0:
        raise ValueError("Expected a non-empty BGR frame.")
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    sharpness_raw = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    sharpness = min(1.0, math.log1p(max(0.0, sharpness_raw)) / math.log1p(1200.0))
    brightness = float(np.mean(gray))
    dark = float(np.mean(gray < 8))
    clipped = float(np.mean(gray > 247))
    exposure = max(0.0, 1.0 - abs(brightness - 128.0) / 128.0)
    exposure *= max(0.0, 1.0 - dark * 1.5 - clipped * 1.5)
    contrast = min(1.0, float(np.std(gray)) / 64.0)
    selected_weights = weights or QualityWeights()
    total = (
        selected_weights.sharpness * sharpness
        + selected_weights.exposure * exposure
        + selected_weights.contrast * contrast
    )
    return {
        "sharpness": round(sharpness, 5),
        "exposure": round(exposure, 5),
        "contrast": round(contrast, 5),
        "brightness": round(brightness, 3),
        "total": round(total, 5),
    }


def select_quality_scores(
    scores: list[dict[str, Any]],
    thresholds: QualityThresholds,
    *,
    profile_id: str | None = None,
) -> dict[str, Any]:
    """Apply profile floors and rank eligible shots without opening any media."""
    if not scores:
        raise MediaError("No shots were available for quality scoring.")
    shot_ids = [item.get("shot_id") for item in scores]
    if any(not isinstance(shot_id, str) or not shot_id for shot_id in shot_ids):
        raise MediaError("Quality scores contain a missing or invalid shot ID.")
    if len(shot_ids) != len(set(shot_ids)):
        raise MediaError("Quality scores contain duplicate shot IDs.")

    metric_floors = {
        "total": thresholds.min_total_score,
        "sharpness": thresholds.min_sharpness,
        "exposure": thresholds.min_exposure,
        "contrast": thresholds.min_contrast,
    }
    eligible: list[dict[str, Any]] = []
    for item in scores:
        passes = True
        for metric, floor in metric_floors.items():
            value = item.get(metric)
            if (
                not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(float(value))
            ):
                raise MediaError(
                    f"Quality score for {item['shot_id']} has invalid metric: {metric}"
                )
            if float(value) < floor:
                passes = False
        if passes:
            eligible.append(item)

    if not eligible:
        raise MediaError(
            "No shots meet the selected creative profile quality thresholds.",
            hint=f"profile_id={profile_id or 'default'}",
        )
    ranked = sorted(
        eligible,
        key=lambda item: (float(item["total"]), str(item["shot_id"])),
    )
    keep_count = max(1, math.ceil(len(ranked) * thresholds.selection_ratio))
    selected_ids = {str(item["shot_id"]) for item in ranked[-keep_count:]}
    chronological = [
        str(item["shot_id"]) for item in scores if str(item["shot_id"]) in selected_ids
    ]
    return {
        "quality_profile_id": profile_id,
        "quality_thresholds": thresholds.model_dump(mode="json"),
        "eligible_count": len(eligible),
        "threshold_rejected_count": len(scores) - len(eligible),
        "selected_count": len(chronological),
        "selection_ratio": round(len(chronological) / len(scores), 4),
        "selected_shot_ids": chronological,
    }


def score_documents(
    documents: tuple[ShotsDocument, ...],
    media_paths: dict[str, Path],
    *,
    policy: ProtectionPolicy,
    reader: SourceReader,
    profile: CreativeProfile | None = None,
) -> dict[str, Any]:
    """Sample one midpoint frame per detected shot and rank without changing sources."""
    scores: list[dict[str, Any]] = []
    thresholds = profile.quality_thresholds if profile is not None else QualityThresholds()
    for document in documents:
        source = media_paths.get(document.media_id)
        if source is None:
            raise MediaError(f"Quality scorer source path missing: {document.media_id}")
        resolved = source.resolve(strict=True)
        if policy.role_of(resolved) is not PathRole.SOURCE:
            raise MediaError(f"Quality scorer refused non-source path: {source}")
        before = reader.check(resolved)
        capture = cv2.VideoCapture(str(resolved))
        if not capture.isOpened():
            capture.release()
            raise MediaError(f"Quality scorer could not open: {document.relative_path}")
        try:
            for shot in document.shots:
                midpoint = (shot.start_frame + shot.end_frame - 1) // 2
                capture.set(cv2.CAP_PROP_POS_FRAMES, midpoint)
                ok, frame = capture.read()
                if not ok or frame is None:
                    raise MediaError(
                        "Quality scorer could not decode frame "
                        f"{midpoint}: {document.relative_path}"
                    )
                frame_array: NDArray[np.uint8] = np.asarray(frame, dtype=np.uint8)
                metrics = (
                    score_frame(frame_array)
                    if profile is None
                    else score_frame(frame_array, weights=thresholds.weights)
                )
                scores.append(
                    {
                        "shot_id": shot.id,
                        "media_id": document.media_id,
                        "start_frame": shot.start_frame,
                        "end_frame": shot.end_frame,
                        "duration_frames": shot.duration_frames,
                        **metrics,
                    }
                )
        finally:
            capture.release()
        after = reader.check(resolved)
        if before != after:
            raise MediaError(f"Source integrity changed during quality scoring: {source}")

    selection = select_quality_scores(
        scores,
        thresholds,
        profile_id=profile.profile_id if profile is not None else None,
    )
    return {
        "schema": "ai-editor-shot-quality/1",
        "method": "opencv_laplacian_exposure_contrast",
        "scoring": "heuristic_not_semantic_ai",
        "shot_count": len(scores),
        **selection,
        "shots": scores,
        "source_policy": "read_only",
    }
