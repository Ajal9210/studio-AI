"""Synthetic unit tests for beat detection and profile-aware shot pacing."""

from __future__ import annotations

import numpy as np
import pytest

from wedding_editor.analysis.beat_sync import (
    apply_shot_pacing_and_beats,
    detect_beats_from_audio,
)
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem


def _synthetic_click_track(*, bpm: float = 120.0, seconds: float = 8.0, rate: int = 16000):
    t = np.arange(int(seconds * rate), dtype=np.float64) / rate
    audio = np.random.default_rng(7).normal(0.0, 0.01, t.size)
    period = 60.0 / bpm
    beat_time = 0.0
    while beat_time < seconds:
        center = int(round(beat_time * rate))
        burst_len = min(int(0.04 * rate), max(0, t.size - center))
        if burst_len > 0:
            envelope = np.hanning(burst_len)
            audio[center : center + burst_len] += 0.8 * envelope
        beat_time += period
    return audio.astype(np.float32)


def test_detect_beats_finds_120_bpm_click_track() -> None:
    audio = _synthetic_click_track(bpm=120.0, seconds=8.0, rate=16000)
    markers = detect_beats_from_audio(
        audio,
        16000,
        sequence_fps_num=25,
        sequence_fps_den=1,
    )
    assert len(markers) >= 12
    assert markers[0].is_downbeat is True
    intervals = [b.frame - a.frame for a, b in zip(markers, markers[1:], strict=False)]
    avg_interval = sum(intervals) / len(intervals)
    assert 11.0 <= avg_interval <= 14.0


def test_detect_beats_rejects_silent_audio() -> None:
    silent = np.zeros(16000 * 4, dtype=np.float32)
    with pytest.raises(MediaError, match="ritmik"):
        detect_beats_from_audio(silent, 16000)


def test_apply_shot_pacing_and_beats_trims_and_snaps_contiguously() -> None:
    profile = load_profile_catalog().get("motion_design")
    audio = _synthetic_click_track(bpm=120.0, seconds=10.0, rate=16000)
    markers = detect_beats_from_audio(
        audio,
        16000,
        sequence_fps_num=profile.fps_num,
        sequence_fps_den=profile.fps_den,
    )
    edl = EDL(
        sequence=EDLSchema(
            sequence_fps_num=profile.fps_num,
            sequence_fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        items=(
            TimelineItem(
                media_id="m1",
                src_in_frames=0,
                src_out_frames=240,
                rec_in_frames=0,
                rec_out_frames=240,
                src_fps_num=30,
                src_fps_den=1,
            ),
            TimelineItem(
                media_id="m2",
                src_in_frames=0,
                src_out_frames=180,
                rec_in_frames=240,
                rec_out_frames=420,
                src_fps_num=30,
                src_fps_den=1,
            ),
        ),
    )
    paced, stats = apply_shot_pacing_and_beats(edl, profile=profile, beats=markers)
    assert stats.trimmed_shots == 2
    assert stats.beat_snapped_shots >= 1
    assert stats.beat_sync_applied is True
    assert paced.items[0].rec_in_frames == 0
    assert paced.items[1].rec_in_frames == paced.items[0].rec_out_frames
    assert paced.items[0].record_duration_frames <= round(profile.shot_max_seconds * 30)
