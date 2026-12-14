from __future__ import annotations

import numpy as np
import pytest

from wedding_editor.analysis.audio_sync import estimate_audio_offset
from wedding_editor.core.errors import MediaError


def _speech_like_noise(seed: int, seconds: float = 12.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    sample_rate = 16000
    samples = rng.normal(0.0, 0.15, int(sample_rate * seconds)).astype(np.float32)
    envelope = np.repeat(rng.uniform(0.05, 1.0, int(seconds * 100) + 1), 160)
    envelope = envelope[: samples.size]
    return samples * envelope


def test_audio_sync_detects_positive_offset_with_frame_accuracy() -> None:
    reference = _speech_like_noise(42)
    delay_samples = int(0.72 * 16000)
    delayed = np.concatenate(
        [np.zeros(delay_samples, dtype=np.float32), reference[:-delay_samples]]
    )
    result = estimate_audio_offset(
        "CAM_A",
        "CAM_B",
        reference,
        delayed,
        sample_rate=16000,
        sequence_fps=25.0,
        max_offset_seconds=2.0,
        min_confidence_db=3.0,
    )
    assert result.offset_frames == 18
    assert result.status == "ok"
    assert result.confidence_db >= 3.0


def test_audio_sync_preserves_sub_frame_offset_precision() -> None:
    reference = _speech_like_noise(123)
    delay_samples = int(0.725 * 16000)
    delayed = np.concatenate(
        [np.zeros(delay_samples, dtype=np.float32), reference[:-delay_samples]]
    )
    result = estimate_audio_offset(
        "CAM_A",
        "CAM_B",
        reference,
        delayed,
        sample_rate=16000,
        sequence_fps=25.0,
        max_offset_seconds=2.0,
        min_confidence_db=3.0,
    )
    assert result.offset_frames == 18
    assert result.offset_seconds == pytest.approx(0.725, abs=0.005)


def test_audio_sync_detects_negative_offset() -> None:
    reference = _speech_like_noise(7)
    delay_samples = int(0.48 * 16000)
    earlier = np.concatenate(
        [np.zeros(delay_samples, dtype=np.float32), reference[:-delay_samples]]
    )
    result = estimate_audio_offset(
        "CAM_A",
        "CAM_B",
        earlier,
        reference,
        sample_rate=16000,
        sequence_fps=25.0,
        max_offset_seconds=2.0,
        min_confidence_db=3.0,
    )
    assert result.offset_frames == -12
    assert result.status == "ok"


def test_audio_sync_rejects_silent_audio() -> None:
    silent = np.zeros(16000 * 3, dtype=np.float32)
    with pytest.raises(MediaError, match="o'zgarish"):
        estimate_audio_offset("A", "B", silent, silent)


def test_audio_sync_rejects_invalid_waveform() -> None:
    bad = np.full(16000 * 3, np.nan, dtype=np.float32)
    good = _speech_like_noise(1)
    with pytest.raises(MediaError, match="NaN"):
        estimate_audio_offset("A", "B", bad, good)


def test_audio_sync_rejects_too_little_overlap() -> None:
    reference = _speech_like_noise(11, seconds=12.0)
    short_clip = _speech_like_noise(12, seconds=1.5)
    with pytest.raises(MediaError, match="enough overlapping material"):
        estimate_audio_offset(
            "CAM_A",
            "CAM_B",
            reference,
            short_clip,
            sample_rate=16000,
            sequence_fps=25.0,
            max_offset_seconds=2.0,
            min_confidence_db=3.0,
        )


def test_audio_sync_marks_unrelated_audio_as_low_confidence() -> None:
    first = _speech_like_noise(101)
    unrelated = _speech_like_noise(202)
    result = estimate_audio_offset(
        "CAM_A",
        "CAM_B",
        first,
        unrelated,
        sample_rate=16000,
        sequence_fps=25.0,
        max_offset_seconds=2.0,
        min_confidence_db=3.0,
    )
    assert result.status == "low_confidence"
