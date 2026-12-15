from __future__ import annotations

import numpy as np
import pytest

from wedding_editor.analysis.audio_drift import estimate_audio_drift


def _audio(seed: int, seconds: float = 60.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    count = int(seconds * 100)
    envelope = np.repeat(rng.uniform(0.05, 1.0, count), 160)
    noise = rng.normal(0.0, 0.15, envelope.size)
    return (noise * envelope).astype(np.float32)


def test_audio_drift_reports_stable_clock_for_identical_recordings() -> None:
    reference = _audio(41)
    result = estimate_audio_drift(
        "CAM_A",
        "CAM_B",
        reference,
        reference.copy(),
        sample_rate=16000,
        initial_offset_seconds=0.0,
        sequence_fps=25.0,
    )
    assert result.status == "stable"
    assert result.drift_ppm is not None
    assert abs(result.drift_ppm) < 100.0
    assert len(result.windows) >= 3


def test_audio_drift_detects_variable_clock_rate() -> None:
    reference = _audio(73)
    source_positions = np.arange(reference.size, dtype=np.float64)
    slower_positions = source_positions / 1.0005
    drifted = np.interp(
        slower_positions,
        source_positions,
        reference.astype(np.float64),
        left=0.0,
        right=0.0,
    ).astype(np.float32)
    result = estimate_audio_drift(
        "CAM_A",
        "CAM_B",
        reference,
        drifted,
        sample_rate=16000,
        initial_offset_seconds=0.0,
        sequence_fps=25.0,
        max_drift_ppm=100.0,
    )
    assert result.status == "drift_detected"
    assert result.drift_ppm is not None
    assert abs(result.drift_ppm) > 100.0
    assert result.reason is not None


def test_audio_drift_does_not_claim_stability_for_short_overlap() -> None:
    short = _audio(12, seconds=12.0)
    result = estimate_audio_drift(
        "CAM_A",
        "CAM_B",
        short,
        short.copy(),
        sample_rate=16000,
        initial_offset_seconds=0.0,
        sequence_fps=25.0,
    )
    assert result.status == "insufficient_data"
    assert result.drift_ppm is None



def test_audio_drift_rejects_non_finite_configuration() -> None:
    audio = _audio(99)
    with pytest.raises(ValueError, match="invalid timing parameters"):
        estimate_audio_drift(
            "CAM_A",
            "CAM_B",
            audio,
            audio.copy(),
            sample_rate=16000,
            initial_offset_seconds=0.0,
            sequence_fps=25.0,
            window_seconds=float("nan"),
        )


def test_audio_drift_rejects_non_integer_window_count() -> None:
    audio = _audio(100)
    with pytest.raises(ValueError, match="invalid timing parameters"):
        estimate_audio_drift(
            "CAM_A",
            "CAM_B",
            audio,
            audio.copy(),
            sample_rate=16000,
            initial_offset_seconds=0.0,
            sequence_fps=25.0,
            max_windows=3.5,
        )
