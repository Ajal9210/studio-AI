"""Tests for Phase 5 Audio, Text (UZ/RU/EN) and Motion engines."""

from __future__ import annotations

import numpy as np

from wedding_editor.analysis.audio_engine import (
    build_audio_plan,
    detect_speech_pauses,
    measure_audio_loudness,
)
from wedding_editor.analysis.motion_engine import build_motion_plan
from wedding_editor.analysis.text_engine import (
    SubtitleCue,
    align_transcript_to_speech_intervals,
    build_text_plan,
    export_srt,
    export_vtt,
    validate_subtitle_cues,
)
from wedding_editor.core.creative_profiles import load_profile_catalog


def test_audio_engine_measures_loudness_and_speech_ducking() -> None:
    sr = 16000
    samples = np.zeros(sr * 4, dtype=np.float32)
    t = np.linspace(0.0, 1.5, int(sr * 1.5), endpoint=False)
    samples[int(0.5 * sr) : int(2.0 * sr)] = (0.18 * np.sin(2 * np.pi * 440 * t)).astype(
        np.float32
    )
    loudness = measure_audio_loudness(samples, sr, target_lufs=-14.0)
    assert loudness.clipping_samples == 0
    assert loudness.peak_ok is True
    intervals = detect_speech_pauses(samples, sr)
    assert len(intervals) == 1
    assert 0.4 <= intervals[0].start_seconds <= 0.6

    plan = build_audio_plan(
        profile_id="social_reels",
        duration_seconds=4.0,
        has_original_audio=True,
        has_music=True,
        samples=samples,
        sample_rate=sr,
    )
    assert plan["schema"] == "ai-editor-audio-plan/1"
    assert plan["mix_mode"] == "dialogue_ducked_music"
    assert len(plan["ducking_envelope"]) == 2


def test_text_engine_supports_uz_ru_en_subtitles_and_validation() -> None:
    cues = (
        SubtitleCue(
            cue_id="c1",
            language="uz",
            start_ms=0,
            end_ms=1500,
            text="Assalomu alaykum, xush kelibsiz!",
            speaker="Boshlovchi",
        ),
        SubtitleCue(
            cue_id="c2",
            language="ru",
            start_ms=1600,
            end_ms=3000,
            text="Добро пожаловать на презентацию!",
        ),
        SubtitleCue(
            cue_id="c3",
            language="en",
            start_ms=3100,
            end_ms=4500,
            text="Welcome to the final highlight reel.",
        ),
    )
    validation = validate_subtitle_cues(cues)
    assert validation.valid is True
    srt = export_srt(cues)
    vtt = export_vtt(cues)
    assert "00:00:00,000 --> 00:00:01,500" in srt
    assert "WEBVTT" in vtt

    plan = build_text_plan(profile_id="social_reels", language="uz", cues=cues)
    assert plan["supported_languages"] == ["uz", "ru", "en"]
    assert plan["asr_status"] == "external_transcript_loaded"

    sr = 16000
    speech = np.full(sr * 2, 0.15, dtype=np.float32)
    aligned = align_transcript_to_speech_intervals(
        detect_speech_pauses(speech, sr),
        ["Salom dunyo!"],
        language="uz",
    )
    assert len(aligned) == 1
    assert aligned[0].origin == "speech_pause_aligned"


def test_motion_engine_builds_templates_for_motion_and_social_profiles() -> None:
    catalog = load_profile_catalog()
    motion_profile = catalog.get("motion_design")
    motion_plan = build_motion_plan(
        motion_profile, sequence_name="Motion Intro", duration_frames=180
    )
    assert motion_plan["schema"] == "ai-editor-motion-plan/1"
    assert motion_plan["layer_count"] == 2
    assert all(
        layer["provenance"] == "deterministic_template"
        for layer in motion_plan["layers"]
    )
