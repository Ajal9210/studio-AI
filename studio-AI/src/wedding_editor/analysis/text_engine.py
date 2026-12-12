"""Phase 5 Text & Multilingual Subtitles Engine (UZ, RU, EN).

Manages editable subtitle cues, safe-area & overflow validation, speech-pause
alignment, external ASR transcript import, and SRT/WebVTT export. Never
fabricates spoken dialogue when no ASR transcript is provided.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .audio_engine import SpeechInterval

SupportedLanguage = Literal["uz", "ru", "en"]
CueOrigin = Literal["asr_transcript", "speech_pause_aligned", "manual_template"]


class SubtitleCue(BaseModel):
    """One timed editable subtitle cue."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    cue_id: str = Field(min_length=1, max_length=64)
    language: SupportedLanguage = "uz"
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=300)
    speaker: str | None = Field(default=None, max_length=80)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    origin: CueOrigin = "asr_transcript"

    @model_validator(mode="after")
    def check_timing(self) -> SubtitleCue:
        if self.end_ms <= self.start_ms:
            raise ValueError("Subtitle end_ms must be strictly greater than start_ms.")
        return self


class SubtitleValidationResult(BaseModel):
    """QC summary for subtitle timing, overflow and safe-area constraints."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    valid: bool
    cue_count: int = Field(ge=0)
    overlap_errors: tuple[str, ...] = ()
    overflow_warnings: tuple[str, ...] = ()
    safe_area_margin_px: int = Field(ge=0)


def _format_srt_timestamp(ms: int) -> str:
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _format_vtt_timestamp(ms: int) -> str:
    return _format_srt_timestamp(ms).replace(",", ".")


def validate_subtitle_cues(
    cues: Sequence[SubtitleCue],
    *,
    max_chars_per_line: int = 42,
    max_lines: int = 2,
    width: int = 1920,
    height: int = 1080,
) -> SubtitleValidationResult:
    """Validate cue ordering, overlaps, line lengths and title-safe margins."""
    ordered = sorted(cues, key=lambda item: (item.start_ms, item.end_ms))
    overlap_errors: list[str] = []
    overflow_warnings: list[str] = []

    for idx, cue in enumerate(ordered):
        lines = cue.text.splitlines() or [cue.text]
        if len(lines) > max_lines:
            overflow_warnings.append(
                f"{cue.cue_id}: {len(lines)} lines exceeds max {max_lines}"
            )
        for line in lines:
            if len(line) > max_chars_per_line:
                overflow_warnings.append(
                    f"{cue.cue_id}: line length {len(line)} exceeds {max_chars_per_line}"
                )
        if idx > 0 and cue.start_ms < ordered[idx - 1].end_ms:
            overlap_errors.append(
                f"{ordered[idx - 1].cue_id} overlaps with {cue.cue_id}"
            )

    safe_margin = max(24, round(min(width, height) * 0.05))
    return SubtitleValidationResult(
        valid=not overlap_errors and not overflow_warnings,
        cue_count=len(ordered),
        overlap_errors=tuple(overlap_errors),
        overflow_warnings=tuple(overflow_warnings),
        safe_area_margin_px=safe_margin,
    )


def align_transcript_to_speech_intervals(
    intervals: Sequence[SpeechInterval],
    transcript_lines: Sequence[str],
    *,
    language: SupportedLanguage = "uz",
    speaker: str | None = None,
) -> tuple[SubtitleCue, ...]:
    """Align provided transcript lines onto detected speech intervals."""
    cues: list[SubtitleCue] = []
    for index, (interval, raw_line) in enumerate(
        zip(intervals, transcript_lines, strict=False), start=1
    ):
        text = raw_line.strip()
        if not text:
            continue
        start_ms = max(0, round(interval.start_seconds * 1000))
        end_ms = max(start_ms + 250, round(interval.end_seconds * 1000))
        cues.append(
            SubtitleCue(
                cue_id=f"cue-{index:03d}",
                language=language,
                start_ms=start_ms,
                end_ms=end_ms,
                text=text,
                speaker=speaker,
                confidence=0.85,
                origin="speech_pause_aligned",
            )
        )
    return tuple(cues)


def load_asr_transcript_json(path: Path) -> tuple[SubtitleCue, ...]:
    """Load validated multilingual subtitle cues from an external ASR JSON file."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_cues = payload.get("cues", payload) if isinstance(payload, dict) else payload
    if not isinstance(raw_cues, list):
        raise ValueError("ASR transcript JSON must contain a list of cues.")
    return tuple(SubtitleCue.model_validate(item) for item in raw_cues)


def export_srt(cues: Sequence[SubtitleCue]) -> str:
    """Serialize editable cues to SubRip (.srt) format."""
    ordered = sorted(cues, key=lambda item: (item.start_ms, item.end_ms))
    blocks: list[str] = []
    for index, cue in enumerate(ordered, start=1):
        prefix = f"[{cue.speaker}] " if cue.speaker else ""
        blocks.append(
            f"{index}\n"
            f"{_format_srt_timestamp(cue.start_ms)} --> {_format_srt_timestamp(cue.end_ms)}\n"
            f"{prefix}{cue.text}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_vtt(cues: Sequence[SubtitleCue]) -> str:
    """Serialize editable cues to WebVTT (.vtt) format."""
    ordered = sorted(cues, key=lambda item: (item.start_ms, item.end_ms))
    lines = ["WEBVTT", ""]
    for cue in ordered:
        prefix = f"<v {cue.speaker}>" if cue.speaker else ""
        lines.append(
            f"{_format_vtt_timestamp(cue.start_ms)} --> {_format_vtt_timestamp(cue.end_ms)}"
        )
        lines.append(f"{prefix}{cue.text}")
        lines.append("")
    return "\n".join(lines)


def build_text_plan(
    *,
    profile_id: str | None,
    language: SupportedLanguage = "uz",
    cues: Sequence[SubtitleCue] = (),
    width: int = 1920,
    height: int = 1080,
) -> dict[str, Any]:
    """Create a structured subtitle/text report for the active profile."""
    validation = validate_subtitle_cues(cues, width=width, height=height)
    return {
        "schema": "ai-editor-text-plan/1",
        "profile_id": profile_id,
        "default_language": language,
        "supported_languages": ["uz", "ru", "en"],
        "asr_status": "external_transcript_loaded" if cues else "awaiting_asr_or_transcript",
        "validation": validation.model_dump(mode="json"),
        "cues": [item.model_dump(mode="json") for item in cues],
    }


__all__ = [
    "CueOrigin",
    "SubtitleCue",
    "SubtitleValidationResult",
    "SupportedLanguage",
    "align_transcript_to_speech_intervals",
    "build_text_plan",
    "export_srt",
    "export_vtt",
    "load_asr_transcript_json",
    "validate_subtitle_cues",
]
