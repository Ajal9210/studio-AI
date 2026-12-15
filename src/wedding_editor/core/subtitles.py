"""Validated transcript contracts and deterministic SubRip (SRT) serialization.

This module formats supplied transcript text only. It does not claim to perform ASR.
"""
from __future__ import annotations

import textwrap
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class TranscriptSegment(BaseModel):
    """One timed, human- or ASR-supplied speech segment; timebase is milliseconds."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_ms: Annotated[int, Field(ge=0)]
    end_ms: Annotated[int, Field(gt=0)]
    text: Annotated[str, Field(min_length=1, max_length=5000)]
    speaker: Annotated[str | None, Field(default=None, max_length=120)]

    @field_validator("text")
    @classmethod
    def normalize_text(cls, value: str) -> str:
        normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not normalized:
            raise ValueError("Transcript segment text must not be blank.")
        return normalized

    @model_validator(mode="after")
    def validate_time_range(self) -> TranscriptSegment:
        if self.end_ms <= self.start_ms:
            raise ValueError("Transcript segment end_ms must be greater than start_ms.")
        return self


class TranscriptDocument(BaseModel):
    """Versioned transcript input accepted by the Studio AI subtitle formatter."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(default="studio-ai-transcript/1", alias="schema")
    language: Annotated[str | None, Field(default=None, min_length=2, max_length=24)]
    segments: Annotated[tuple[TranscriptSegment, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def validate_order(self) -> TranscriptDocument:
        previous_start = -1
        for segment in self.segments:
            if segment.start_ms < previous_start:
                raise ValueError("Transcript segments must be ordered by start_ms.")
            previous_start = segment.start_ms
        return self

    @field_validator("schema_version")
    @classmethod
    def validate_schema(cls, value: str) -> str:
        if value != "studio-ai-transcript/1":
            raise ValueError(f"Unsupported transcript schema: {value}")
        return value


def _srt_timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _wrap_display_text(value: str, width: int) -> str:
    """Wrap presentation text without splitting words or mutating the transcript."""
    normalized = " ".join(value.split())
    if not normalized:
        return ""
    return "\n".join(
        textwrap.wrap(
            normalized,
            width=width,
            break_long_words=False,
            break_on_hyphens=False,
        )
    )


def transcript_to_srt(
    document: TranscriptDocument,
    *,
    line_width: int | None = None,
) -> str:
    """Serialize a transcript to SRT, optionally wrapping display lines.

    Omitting line_width preserves the original text layout for backwards
    compatibility. Wrapping affects only the generated SRT string, never the
    immutable TranscriptDocument. Words longer than the width remain intact.
    """
    if line_width is not None and (
        isinstance(line_width, bool) or not isinstance(line_width, int) or line_width <= 0
    ):
        raise ValueError("line_width must be a positive integer or None")

    blocks: list[str] = []
    for index, segment in enumerate(document.segments, start=1):
        text = segment.text
        if segment.speaker:
            text = f"{segment.speaker}: {text}"
        if line_width is not None:
            text = _wrap_display_text(text, line_width)
        blocks.append(
            f"{index}\n"
            f"{_srt_timestamp(segment.start_ms)} --> {_srt_timestamp(segment.end_ms)}\n"
            f"{text}"
        )
    return "\n\n".join(blocks) + "\n"
