"""Deterministic music beat detection and profile-aware shot pacing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf  # type: ignore[import-untyped]
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field
from scipy import signal  # type: ignore[import-untyped]

from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.errors import MediaError, ToolIntegrityError, WriteDeniedError
from wedding_editor.core.models import EDL, EDLSchema, TimelineItem
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.runtime_guard import run_tool
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader


class BeatMarker(BaseModel):
    """Single detected beat position in sequence frame units."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    beat_index: int = Field(ge=0)
    frame: int = Field(ge=0)
    time_seconds: float = Field(ge=0.0)
    is_downbeat: bool = False
    strength: float = Field(ge=0.0, le=1.0)


@dataclass(frozen=True, slots=True)
class PacingStats:
    """Summary of how shot pacing and beat snapping affected an EDL."""

    trimmed_shots: int
    beat_snapped_shots: int
    beat_sync_applied: bool


def _round_half_up(value: Fraction) -> int:
    if value < 0:
        raise ValueError("Frame count cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def detect_beats_from_audio(
    samples: NDArray[np.float32],
    sample_rate: int,
    *,
    sequence_fps_num: int = 25,
    sequence_fps_den: int = 1,
    min_bpm: float = 70.0,
    max_bpm: float = 170.0,
    downbeat_every: int = 4,
    hop_seconds: float = 0.01,
) -> tuple[BeatMarker, ...]:
    """Detect rhythmic beat markers from a mono or stereo audio waveform."""
    if sample_rate <= 0 or sequence_fps_num <= 0 or sequence_fps_den <= 0:
        raise ValueError("Sample rate and sequence frame rate must be positive.")
    if min_bpm <= 0 or max_bpm <= min_bpm or downbeat_every < 1 or hop_seconds <= 0:
        raise ValueError("Invalid beat detection parameters.")

    if samples.ndim == 2:
        mono = np.mean(samples, axis=1, dtype=np.float64)
    elif samples.ndim == 1:
        mono = samples.astype(np.float64, copy=False)
    else:
        raise MediaError("Audio waveform 1D yoki 2D bo'lishi kerak.")

    if mono.size < sample_rate:
        raise MediaError("Beat aniqlash uchun musiqa davomiyligi juda qisqa.")
    if not np.isfinite(mono).all():
        raise MediaError("Musiqa waveform ichida NaN yoki infinity bor.")

    hop = max(1, round(sample_rate * hop_seconds))
    usable = (mono.size // hop) * hop
    if usable < hop * 20:
        raise MediaError("Beat aniqlash uchun yetarli audio bloklari yo'q.")

    blocks = mono[:usable].reshape(-1, hop)
    rms = np.sqrt(np.mean(np.square(blocks), axis=1))
    if float(np.max(rms)) < 1e-6 or float(np.std(rms)) < 1e-7:
        raise MediaError("Musiqa signalida ritmik o'zgarish topilmadi.")

    onset = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    if float(np.max(onset)) < 1e-7:
        onset = np.maximum(0.0, rms - float(np.mean(rms)))
    onset_norm = onset / max(float(np.max(onset)), 1e-12)

    centered = onset_norm - float(np.mean(onset_norm))
    corr = signal.correlate(centered, centered, mode="full", method="fft")
    mid = corr.size // 2
    acf = corr[mid:]

    min_lag = max(1, round((60.0 / max_bpm) / hop_seconds))
    max_lag = min(acf.size - 1, round((60.0 / min_bpm) / hop_seconds))
    if max_lag <= min_lag:
        raise MediaError("Musiqa davomiyligi BPM oralig'i uchun juda qisqa.")

    best_lag = min_lag + int(np.argmax(acf[min_lag : max_lag + 1]))
    period_frames = float(best_lag)

    best_phase = 0.0
    best_energy = -1.0
    for phase_idx in range(best_lag):
        grid = np.arange(phase_idx, onset_norm.size, period_frames).round().astype(int)
        grid = grid[grid < onset_norm.size]
        energy = float(np.sum(onset_norm[grid]))
        if energy > best_energy:
            best_energy = energy
            best_phase = float(phase_idx)

    seq_fps = Fraction(sequence_fps_num, sequence_fps_den)
    search_radius = max(1, round(0.06 / hop_seconds))
    positions = np.arange(best_phase, onset_norm.size, period_frames)

    markers: list[BeatMarker] = []
    last_frame = -1
    for beat_idx, raw_pos in enumerate(positions):
        center = round(float(raw_pos))
        lo = max(0, center - search_radius)
        hi = min(onset_norm.size, center + search_radius + 1)
        local_idx = lo + int(np.argmax(onset_norm[lo:hi]))
        time_sec = float(local_idx * hop / sample_rate)
        seq_frame = _round_half_up(Fraction(local_idx * hop, sample_rate) * seq_fps)
        if seq_frame <= last_frame:
            continue
        last_frame = seq_frame
        strength = min(1.0, max(0.0, float(onset_norm[local_idx])))
        markers.append(
            BeatMarker(
                beat_index=beat_idx,
                frame=seq_frame,
                time_seconds=round(time_sec, 4),
                is_downbeat=(beat_idx % downbeat_every == 0),
                strength=round(strength, 4),
            )
        )
    return tuple(markers)


def extract_music_beats(
    music_path: Path,
    *,
    source_root: Path,
    config: AppConfig,
    policy: ProtectionPolicy,
    writer: SafeWriter,
    sequence: EDLSchema,
) -> tuple[dict[str, Any], tuple[BeatMarker, ...]]:
    """Extract a mono WAV from ``music_path`` read-only and detect beat markers."""
    if policy.role_of(writer.root) is not PathRole.OUTPUT:
        raise MediaError("Beat sync output papkasi OUTPUT sifatida tasdiqlanmagan.")
    resolved_music = music_path.resolve(strict=True)
    resolved_source = source_root.resolve(strict=True)
    if (
        not resolved_music.is_file()
        or not resolved_music.is_relative_to(resolved_source)
        or policy.role_of(resolved_music) is not PathRole.SOURCE
    ):
        raise MediaError("Musiqa fayli tasdiqlangan SOURCE ichida emas.")

    if not config.ffmpeg_exe.is_file():
        report: dict[str, Any] = {
            "schema": "ai-editor-beat-sync/1",
            "status": "skipped_no_ffmpeg",
            "reason": "Pinned FFmpeg topilmadi.",
            "beats": [],
            "source_policy": "read_only",
        }
        writer.write_json("beats_report.json", report)
        return report, ()

    try:
        pinned = load_pinned_tools(config.ffmpeg_dir)
        pinned.verify()
    except (OSError, ToolIntegrityError) as exc:
        report = {
            "schema": "ai-editor-beat-sync/1",
            "status": "skipped_tools_unverified",
            "reason": str(exc),
            "beats": [],
            "source_policy": "read_only",
        }
        writer.write_json("beats_report.json", report)
        return report, ()

    reader = SourceReader(policy)
    before = reader.check(resolved_music)
    wav_path = writer.path("music_beats.wav")
    try:
        result = run_tool(
            config.ffmpeg_exe,
            [
                "-i",
                str(resolved_music),
                "-vn",
                "-map",
                "0:a:0",
                "-ac",
                "1",
                "-ar",
                str(config.sync.sample_rate),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(wav_path),
            ],
            tools_dir=config.ffmpeg_dir,
            policy=policy,
            input_paths=(resolved_music,),
            output_path=wav_path,
            pinned=pinned,
            timeout=300.0,
        )
    except (OSError, WriteDeniedError, ToolIntegrityError) as exc:
        report = {
            "schema": "ai-editor-beat-sync/1",
            "status": "skipped_extraction_error",
            "reason": str(exc),
            "beats": [],
            "source_policy": "read_only",
        }
        writer.write_json("beats_report.json", report)
        return report, ()

    after = reader.check(resolved_music)
    if (
        before.sha256 != after.sha256
        or before.size != after.size
        or before.mtime_ns != after.mtime_ns
    ):
        raise MediaError("Beat ajratish vaqtida musiqa manbasi o'zgardi.")

    if result.returncode != 0 or not wav_path.is_file():
        report = {
            "schema": "ai-editor-beat-sync/1",
            "status": "skipped_audio_decode_failed",
            "reason": (result.stderr or result.stdout)[-500:],
            "beats": [],
            "source_policy": "read_only",
        }
        writer.write_json("beats_report.json", report)
        return report, ()

    samples, rate = sf.read(wav_path, dtype="float32", always_2d=False)
    try:
        markers = detect_beats_from_audio(
            samples,
            int(rate),
            sequence_fps_num=sequence.sequence_fps_num,
            sequence_fps_den=sequence.sequence_fps_den,
        )
    except MediaError as exc:
        report = {
            "schema": "ai-editor-beat-sync/1",
            "status": "no_beats_detected",
            "reason": str(exc),
            "beats": [],
            "source_policy": "read_only",
        }
        writer.write_json("beats_report.json", report)
        return report, ()

    report = {
        "schema": "ai-editor-beat-sync/1",
        "status": "ok" if markers else "no_beats_detected",
        "beat_count": len(markers),
        "downbeat_count": sum(1 for item in markers if item.is_downbeat),
        "beats": [item.model_dump(mode="json") for item in markers],
        "source_policy": "read_only",
    }
    writer.write_json("beats_report.json", report)
    return report, markers


def apply_shot_pacing_and_beats(
    edl: EDL,
    *,
    profile: CreativeProfile,
    beats: Sequence[BeatMarker] = (),
) -> tuple[EDL, PacingStats]:
    """Enforce profile shot pacing caps and snap cut boundaries to music beats."""
    seq_fps = Fraction(edl.sequence.sequence_fps_num, edl.sequence.sequence_fps_den)
    min_seq_frames = max(1, _round_half_up(Fraction(str(profile.shot_min_seconds)) * seq_fps))
    max_seq_frames = max(
        min_seq_frames,
        _round_half_up(Fraction(str(profile.shot_max_seconds)) * seq_fps),
    )

    candidate_beats = (
        [item for item in beats if item.is_downbeat]
        if profile.cut_on == "downbeat"
        else list(beats)
    )
    if not candidate_beats:
        candidate_beats = list(beats)

    use_beats = bool(
        profile.music_sync and profile.cut_on in {"beat", "downbeat"} and candidate_beats
    )
    tolerance = max(2, _round_half_up(seq_fps * Fraction(1, 3)))

    new_items: list[TimelineItem] = []
    record_cursor = 0
    trimmed_shots = 0
    beat_snapped_shots = 0

    for item in edl.items:
        source_fps = Fraction(item.src_fps_num, item.src_fps_den)
        orig_src_len = item.src_out_frames - item.src_in_frames
        orig_rec_len = item.rec_out_frames - item.rec_in_frames

        target_rec_len = min(orig_rec_len, max_seq_frames)
        matched_beat_index: int | None = None

        if use_beats and target_rec_len >= min_seq_frames:
            ideal_cut = record_cursor + target_rec_len
            lower_cut = record_cursor + max(1, min(orig_rec_len, min_seq_frames))
            upper_cut = record_cursor + min(orig_rec_len, max_seq_frames)
            best_marker: BeatMarker | None = None
            best_dist = tolerance + 1
            for marker in candidate_beats:
                if lower_cut <= marker.frame <= upper_cut:
                    dist = abs(marker.frame - ideal_cut)
                    if dist < best_dist:
                        best_dist = dist
                        best_marker = marker
            if best_marker is not None:
                target_rec_len = max(1, best_marker.frame - record_cursor)
                matched_beat_index = best_marker.beat_index
                beat_snapped_shots += 1

        new_src_len = _round_half_up(Fraction(target_rec_len) * source_fps / seq_fps)
        new_src_len = max(1, min(orig_src_len, new_src_len))
        actual_rec_len = max(1, _round_half_up(Fraction(new_src_len) * seq_fps / source_fps))

        if new_src_len < orig_src_len:
            trimmed_shots += 1

        new_items.append(
            item.model_copy(
                update={
                    "src_out_frames": item.src_in_frames + new_src_len,
                    "rec_in_frames": record_cursor,
                    "rec_out_frames": record_cursor + actual_rec_len,
                    "beat_index": matched_beat_index,
                }
            )
        )
        record_cursor += actual_rec_len

    paced_edl = EDL(
        sequence=edl.sequence,
        items=tuple(new_items),
        music_id=edl.music_id,
    )
    stats = PacingStats(
        trimmed_shots=trimmed_shots,
        beat_snapped_shots=beat_snapped_shots,
        beat_sync_applied=bool(use_beats and beat_snapped_shots > 0),
    )
    return paced_edl, stats


__all__ = [
    "BeatMarker",
    "PacingStats",
    "apply_shot_pacing_and_beats",
    "detect_beats_from_audio",
    "extract_music_beats",
]
