"""Tests for Scene Intelligence classification and piecewise audio drift sync."""

from __future__ import annotations

import numpy as np

from wedding_editor.analysis.audio_sync import estimate_piecewise_drift_sync
from wedding_editor.analysis.scene_intelligence import (
    build_scene_index,
    classify_shot_signals,
    compute_motion_energy,
)
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.core.models import Shot


def test_compute_motion_energy_detects_static_vs_moving_frames() -> None:
    frame_a = np.zeros((32, 32, 3), dtype=np.uint8)
    frame_b = np.zeros((32, 32, 3), dtype=np.uint8)
    assert compute_motion_energy(frame_a, frame_b) == 0.0
    frame_b[:, :] = 48
    assert compute_motion_energy(frame_a, frame_b) == 1.0


def test_classify_shot_signals_flags_low_light_and_builds_scene_index() -> None:
    doc = ShotsDocument(
        media_id="cam-a",
        relative_path="cam-a/clip.mp4",
        fps_num=25,
        fps_den=1,
        duration_frames=200,
        shots=(
            Shot(id="s1", media_id="cam-a", start_frame=0, end_frame=125),
            Shot(id="s2", media_id="cam-a", start_frame=125, end_frame=200),
        ),
    )
    quality = {
        "shots": [
            {"shot_id": "s1", "brightness": 40.0, "sharpness": 0.15, "contrast": 0.3},
            {"shot_id": "s2", "brightness": 135.0, "sharpness": 0.72, "contrast": 0.52},
        ]
    }
    report = build_scene_index((doc,), quality_report=quality, profile_id="wedding_cinematic")
    assert report["schema"] == "ai-editor-scene-index/1"
    assert report["shot_count"] == 2
    assert report["review_required_count"] == 1
    first, second = report["shots"]
    assert first["lighting_tier"] == "low_light"
    assert first["needs_review"] is True
    assert "low_light_review" in first["uncertainty_flags"]
    assert second["framing_hint"] == "closeup_detail"
    assert second["needs_review"] is False

    manual = classify_shot_signals(
        shot_id="s3",
        media_id="cam-a",
        start_frame=0,
        end_frame=10,
        fps=25.0,
        motion_energy=0.6,
    )
    assert manual.activity_level == "high_motion"
    assert "short_boundary_shot" in manual.uncertainty_flags


def test_piecewise_drift_sync_estimates_drift_across_windows() -> None:
    sr = 16000
    duration_s = 16
    rng = np.random.default_rng(7)
    base = np.zeros(sr * duration_s, dtype=np.float32)
    for pos in (2.0, 5.5, 9.0, 12.5):
        idx = int(pos * sr)
        base[idx : idx + 1200] = rng.normal(0.0, 0.8, 1200).astype(np.float32)

    # Shift camera_b by +0.20s (5 frames @ 25fps) plus slight clock stretch (5000 ppm)
    t = np.arange(base.size, dtype=np.float64)
    shifted_positions = (t - 0.20 * sr) * (1.0 - 0.005)
    audio_b = np.interp(shifted_positions, t, base, left=0.0, right=0.0).astype(np.float32)

    result = estimate_piecewise_drift_sync(
        "cam-a",
        "cam-b",
        base,
        audio_b,
        sample_rate=sr,
        sequence_fps=25.0,
        window_seconds=6.0,
        step_seconds=3.0,
        min_confidence_db=4.0,
    )
    assert len(result.segments) >= 3
    assert abs(result.base_offset_frames - 5) <= 2
    assert result.drift_ppm != 0.0
