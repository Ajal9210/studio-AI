"""Deterministic Scene Intelligence and shot classification.

Classifies detected shots using visual framing, brightness/exposure, motion
energy (when decoded frames are supplied) and quality signals. Uncertain or
metadata-only estimates are explicitly flagged with confidence and review tags.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.source_reader import SourceReader

from .shots_io import ShotsDocument

FramingHint = Literal[
    "wide_establishing",
    "medium_action",
    "closeup_detail",
    "static_hold",
]
LightingTier = Literal["low_light", "balanced", "bright_highkey"]
ActivityLevel = Literal["high_motion", "moderate", "calm"]


class SceneShotDescriptor(BaseModel):
    """Structured scene classification for one shot with confidence and flags."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_id: str
    media_id: str
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    duration_frames: int = Field(gt=0)
    duration_seconds: float = Field(gt=0.0)
    framing_hint: FramingHint
    lighting_tier: LightingTier
    activity_level: ActivityLevel
    motion_energy: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    uncertainty_flags: tuple[str, ...] = ()
    needs_review: bool = False
    evidence: str


class SceneIndexReport(BaseModel):
    """Schema-versioned SceneIndex output for Phase 2 AI Scene Intelligence."""

    schema_name: Literal["ai-editor-scene-index/1"] = Field(
        default="ai-editor-scene-index/1",
        alias="schema",
    )
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    profile_id: str | None = None
    shot_count: int = Field(ge=0)
    review_required_count: int = Field(ge=0)
    average_confidence: float = Field(ge=0.0, le=1.0)
    shots: tuple[SceneShotDescriptor, ...]
    source_policy: Literal["read_only"] = "read_only"


def compute_motion_energy(
    frame_a: NDArray[np.uint8],
    frame_b: NDArray[np.uint8],
) -> float:
    """Compute normalized inter-frame motion energy in [0.0, 1.0]."""
    if frame_a.shape != frame_b.shape or frame_a.size == 0:
        raise ValueError("Frames must be non-empty and share identical shapes.")
    gray_a = cv2.cvtColor(frame_a, cv2.COLOR_BGR2GRAY)
    gray_b = cv2.cvtColor(frame_b, cv2.COLOR_BGR2GRAY)
    diff = cv2.absdiff(gray_a, gray_b)
    mean_diff = float(np.mean(diff))
    return round(min(1.0, mean_diff / 48.0), 5)


def classify_shot_signals(
    *,
    shot_id: str,
    media_id: str,
    start_frame: int,
    end_frame: int,
    fps: float,
    quality_metrics: dict[str, Any] | None = None,
    motion_energy: float | None = None,
) -> SceneShotDescriptor:
    """Classify one shot deterministically from quality and motion signals."""
    duration_frames = max(1, end_frame - start_frame)
    safe_fps = fps if fps > 0 else 25.0
    duration_seconds = round(duration_frames / safe_fps, 4)

    brightness = (
        float(quality_metrics.get("brightness", 128.0))
        if quality_metrics is not None
        else 128.0
    )
    sharpness = (
        float(quality_metrics.get("sharpness", 0.5))
        if quality_metrics is not None
        else 0.5
    )
    contrast = (
        float(quality_metrics.get("contrast", 0.45))
        if quality_metrics is not None
        else 0.45
    )

    if brightness < 65.0:
        lighting_tier: LightingTier = "low_light"
    elif brightness > 195.0:
        lighting_tier = "bright_highkey"
    else:
        lighting_tier = "balanced"

    effective_motion = (
        motion_energy
        if motion_energy is not None
        else (0.55 if duration_seconds < 2.2 else 0.25 if duration_seconds < 5.0 else 0.12)
    )
    effective_motion = max(0.0, min(1.0, effective_motion))

    if effective_motion >= 0.45:
        activity_level: ActivityLevel = "high_motion"
    elif effective_motion >= 0.18:
        activity_level = "moderate"
    else:
        activity_level = "calm"

    if activity_level == "calm" and duration_seconds >= 4.5:
        framing_hint: FramingHint = "static_hold"
    elif sharpness >= 0.55 and contrast >= 0.35 and duration_seconds <= 3.5:
        framing_hint = "closeup_detail"
    elif activity_level == "high_motion":
        framing_hint = "medium_action"
    else:
        framing_hint = "wide_establishing"

    flags: list[str] = []
    confidence = 0.84
    if motion_energy is None:
        flags.append("metadata_only_motion_estimate")
        confidence -= 0.14
    if quality_metrics is None:
        flags.append("missing_quality_metrics")
        confidence -= 0.18
    if lighting_tier == "low_light":
        flags.append("low_light_review")
        confidence -= 0.15
    if sharpness < 0.20:
        flags.append("low_sharpness_review")
        confidence -= 0.15
    if duration_seconds < 0.75:
        flags.append("short_boundary_shot")
        confidence -= 0.10

    confidence = round(max(0.1, min(0.99, confidence)), 4)
    needs_review = confidence < 0.62 or any(
        flag in {"low_light_review", "low_sharpness_review"} for flag in flags
    )
    evidence = (
        f"duration={duration_seconds:.2f}s, brightness={brightness:.1f}, "
        f"sharpness={sharpness:.2f}, motion={effective_motion:.2f}"
    )
    return SceneShotDescriptor(
        shot_id=shot_id,
        media_id=media_id,
        start_frame=start_frame,
        end_frame=end_frame,
        duration_frames=duration_frames,
        duration_seconds=duration_seconds,
        framing_hint=framing_hint,
        lighting_tier=lighting_tier,
        activity_level=activity_level,
        motion_energy=round(effective_motion, 5),
        confidence=confidence,
        uncertainty_flags=tuple(flags),
        needs_review=needs_review,
        evidence=evidence,
    )


def _sample_shot_motion(
    source_path: Path,
    *,
    start_frame: int,
    end_frame: int,
    policy: ProtectionPolicy,
    reader: SourceReader,
) -> float | None:
    resolved = source_path.resolve(strict=True)
    if policy.role_of(resolved) is not PathRole.SOURCE:
        raise MediaError(f"Scene intelligence refused non-source path: {source_path}")
    before = reader.check(resolved)
    capture = cv2.VideoCapture(str(resolved))
    if not capture.isOpened():
        capture.release()
        return None
    try:
        span = end_frame - start_frame
        if span < 3:
            return None
        first_idx = start_frame + max(1, span // 4)
        second_idx = start_frame + max(2, (span * 3) // 4)
        capture.set(cv2.CAP_PROP_POS_FRAMES, first_idx)
        ok_a, frame_a = capture.read()
        capture.set(cv2.CAP_PROP_POS_FRAMES, second_idx)
        ok_b, frame_b = capture.read()
        if not ok_a or not ok_b or frame_a is None or frame_b is None:
            return None
        arr_a = np.asarray(frame_a, dtype=np.uint8)
        arr_b = np.asarray(frame_b, dtype=np.uint8)
        return compute_motion_energy(arr_a, arr_b)
    finally:
        capture.release()
        after = reader.check(resolved)
        if before != after:
            raise MediaError(
                f"Source integrity changed during scene intelligence: {source_path}"
            )


def build_scene_index(
    documents: tuple[ShotsDocument, ...],
    *,
    quality_report: dict[str, Any] | None = None,
    media_paths: dict[str, Path] | None = None,
    policy: ProtectionPolicy | None = None,
    reader: SourceReader | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    """Build a schema-validated SceneIndex payload across all shots."""
    quality_by_shot: dict[str, dict[str, Any]] = {}
    if quality_report is not None:
        for item in quality_report.get("shots", []):
            if isinstance(item, dict) and isinstance(item.get("shot_id"), str):
                quality_by_shot[item["shot_id"]] = item

    descriptors: list[SceneShotDescriptor] = []
    for document in documents:
        fps = document.fps_num / document.fps_den
        source_path = media_paths.get(document.media_id) if media_paths else None
        for shot in document.shots:
            motion: float | None = None
            if source_path is not None and policy is not None and reader is not None:
                motion = _sample_shot_motion(
                    source_path,
                    start_frame=shot.start_frame,
                    end_frame=shot.end_frame,
                    policy=policy,
                    reader=reader,
                )
            descriptors.append(
                classify_shot_signals(
                    shot_id=shot.id,
                    media_id=document.media_id,
                    start_frame=shot.start_frame,
                    end_frame=shot.end_frame,
                    fps=fps,
                    quality_metrics=quality_by_shot.get(shot.id),
                    motion_energy=motion,
                )
            )

    review_count = sum(1 for item in descriptors if item.needs_review)
    avg_conf = (
        round(sum(item.confidence for item in descriptors) / len(descriptors), 4)
        if descriptors
        else 0.0
    )
    report = SceneIndexReport(
        profile_id=profile_id,
        shot_count=len(descriptors),
        review_required_count=review_count,
        average_confidence=avg_conf,
        shots=tuple(descriptors),
    )
    return report.model_dump(mode="json", by_alias=True)


__all__ = [
    "ActivityLevel",
    "FramingHint",
    "LightingTier",
    "SceneIndexReport",
    "SceneShotDescriptor",
    "build_scene_index",
    "classify_shot_signals",
    "compute_motion_energy",
]
