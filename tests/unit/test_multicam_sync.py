from __future__ import annotations

import numpy as np
import pytest

from wedding_editor.analysis.audio_sync import estimate_audio_offset_precise
from wedding_editor.analysis.multicam_sync import estimate_multicam_sync
from wedding_editor.core.errors import MediaError


def _speech_like_noise(seed: int, seconds: float = 36.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    sample_rate = 16_000
    samples = rng.normal(0.0, 0.15, int(sample_rate * seconds)).astype(np.float32)
    envelope = np.repeat(
        rng.uniform(0.05, 1.0, int(seconds * 100) + 1),
        sample_rate // 100,
    )[: samples.size]
    return samples * envelope


def _delayed(samples: np.ndarray, seconds: float) -> np.ndarray:
    delay = round(seconds * 16_000)
    return np.concatenate((np.zeros(delay, dtype=np.float32), samples[:-delay]))


def test_multicam_sync_estimates_offset_and_keeps_source_waveforms_unchanged() -> None:
    reference = _speech_like_noise(123)
    candidate = _delayed(reference, 0.48)
    reference_before = reference.copy()
    candidate_before = candidate.copy()

    report = estimate_multicam_sync(
        {"CAM_A": reference, "CAM_B": candidate},
        sample_rate=16_000,
        sequence_fps=25.0,
        min_confidence_db=3.0,
    )

    assert report.schema == "studio-ai-multicam-sync/1"
    assert report.reference_camera == "CAM_A"
    assert report.source_policy == "read_only"
    assert report.automatic_timeline_alignment is False
    assert len(report.cameras) == 1
    result = report.cameras[0]
    assert result.offset_frames == 12
    assert result.status == "ok"
    assert result.drift_status == "estimated"
    assert len(result.segments) >= 2
    np.testing.assert_array_equal(reference, reference_before)
    np.testing.assert_array_equal(candidate, candidate_before)


def test_multicam_sync_supports_three_cameras() -> None:
    reference = _speech_like_noise(321)
    report = estimate_multicam_sync(
        {
            "CAM_A": reference,
            "CAM_B": _delayed(reference, 0.24),
            "CAM_C": _delayed(reference, 0.64),
        },
        sample_rate=16_000,
        sequence_fps=25.0,
        min_confidence_db=3.0,
    )

    assert len(report.cameras) == 2
    assert {item.camera_id for item in report.cameras} == {"CAM_B", "CAM_C"}
    assert {item.offset_frames for item in report.cameras} == {6, 16}


def test_multicam_sync_supports_four_cameras() -> None:
    reference = _speech_like_noise(88)
    report = estimate_multicam_sync(
        {
            "CAM_A": reference,
            "CAM_B": _delayed(reference, 0.24),
            "CAM_C": _delayed(reference, 0.48),
            "CAM_D": _delayed(reference, 0.72),
        },
        sample_rate=16_000,
        sequence_fps=25.0,
        min_confidence_db=3.0,
    )
    assert len(report.cameras) == 3
    assert {item.camera_id for item in report.cameras} == {"CAM_B", "CAM_C", "CAM_D"}


def test_multicam_sync_rejects_more_than_four_cameras() -> None:
    audio = _speech_like_noise(8)
    with pytest.raises(ValueError, match="2 dan 4"):
        estimate_multicam_sync({"A": audio, "B": audio, "C": audio, "D": audio, "E": audio})


def test_precise_audio_offset_keeps_subframe_measurement() -> None:
    reference = _speech_like_noise(987)
    candidate = _delayed(reference, 0.51)
    result = estimate_audio_offset_precise(
        "CAM_A",
        "CAM_B",
        reference,
        candidate,
        sample_rate=16_000,
        sequence_fps=25.0,
        min_confidence_db=3.0,
    )
    assert result.offset_seconds == pytest.approx(0.51, abs=0.015)
    assert result.offset_frames == 13
    assert result.offset_seconds != pytest.approx(result.offset_frames / 25.0, abs=1e-6)


def test_multicam_sync_rejects_silent_audio() -> None:
    silent = np.zeros(16_000 * 10, dtype=np.float32)
    with pytest.raises(MediaError, match="o'zgarish"):
        estimate_multicam_sync({"A": silent, "B": silent})


def test_multicam_sync_estimates_drift_from_reliable_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wedding_editor.analysis.audio_sync import PreciseAudioOffset

    calls = 0

    def fake_estimate(*_args: object, **_kwargs: object) -> PreciseAudioOffset:
        nonlocal calls
        calls += 1
        frame_offset = 0 if calls == 1 else calls - 2
        return PreciseAudioOffset(
            offset_seconds=frame_offset / 25.0,
            offset_frames=frame_offset,
            confidence_db=20.0,
            status="ok",
        )

    monkeypatch.setattr(
        "wedding_editor.analysis.multicam_sync.estimate_audio_offset_precise", fake_estimate
    )
    audio = np.zeros(16_000 * 36, dtype=np.float32)

    report = estimate_multicam_sync(
        {"CAM_A": audio, "CAM_B": audio},
        sample_rate=16_000,
        sequence_fps=25.0,
        window_seconds=8.0,
        step_seconds=4.0,
        max_abs_drift_ppm=20_000.0,
    )

    assert calls == 9
    assert report.cameras[0].drift_status == "estimated"
    assert report.cameras[0].drift_ppm == pytest.approx(10_000.0, abs=1.0)
