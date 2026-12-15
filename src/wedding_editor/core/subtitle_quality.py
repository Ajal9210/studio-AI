"""Deterministic readability checks for timed subtitle documents.

The analyzer reports potential presentation problems without rewriting transcript text.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Literal

from .subtitles import TranscriptDocument


@dataclass(frozen=True, slots=True)
class SubtitleQualityIssue:
    """One actionable subtitle presentation warning."""

    code: str
    severity: Literal["warning"]
    segment_index: int
    message: str


@dataclass(frozen=True, slots=True)
class SubtitleQualityReport:
    """Stable, JSON-serializable subtitle readability report."""

    schema: str
    segment_count: int
    issue_count: int
    issues: tuple[SubtitleQualityIssue, ...]

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible report without exposing mutable internals."""
        return {
            "schema": self.schema,
            "segment_count": self.segment_count,
            "issue_count": self.issue_count,
            "issues": [asdict(issue) for issue in self.issues],
        }


def analyze_subtitle_quality(
    document: TranscriptDocument,
    *,
    max_characters_per_second: float = 20.0,
    min_duration_ms: int = 700,
    max_duration_ms: int = 7_000,
    max_line_characters: int = 42,
    max_lines: int = 2,
) -> SubtitleQualityReport:
    """Check reading speed, duration, line shape, and adjacent cue overlap.

    Thresholds are configurable. Findings are warnings only: source wording and
    timing are never changed, and overlapping dialogue is not silently removed.
    """
    if (
        isinstance(max_characters_per_second, bool)
        or not isinstance(max_characters_per_second, (int, float))
        or not math.isfinite(max_characters_per_second)
        or max_characters_per_second <= 0
    ):
        raise ValueError("max_characters_per_second must be a finite number greater than zero")

    integer_thresholds = {
        "min_duration_ms": min_duration_ms,
        "max_duration_ms": max_duration_ms,
        "max_line_characters": max_line_characters,
        "max_lines": max_lines,
    }
    for name, value in integer_thresholds.items():
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")

    if min_duration_ms < 0 or max_duration_ms <= 0:
        raise ValueError("Subtitle duration thresholds must be non-negative/positive")
    if max_duration_ms < min_duration_ms:
        raise ValueError("max_duration_ms must be greater than or equal to min_duration_ms")
    if max_line_characters <= 0 or max_lines <= 0:
        raise ValueError("Subtitle line limits must be greater than zero")

    issues: list[SubtitleQualityIssue] = []
    segments = document.segments
    for index, segment in enumerate(segments, start=1):
        duration_ms = segment.end_ms - segment.start_ms
        visible_characters = sum(not character.isspace() for character in segment.text)
        characters_per_second = visible_characters * 1000 / duration_ms
        lines = segment.text.splitlines() or [segment.text]

        if duration_ms < min_duration_ms:
            issues.append(SubtitleQualityIssue(
                "cue_too_short", "warning", index,
                f"Cue duration is {duration_ms} ms; recommended minimum is "
                f"{min_duration_ms} ms.",
            ))
        if duration_ms > max_duration_ms:
            issues.append(SubtitleQualityIssue(
                "cue_too_long", "warning", index,
                f"Cue duration is {duration_ms} ms; recommended maximum is "
                f"{max_duration_ms} ms.",
            ))
        if characters_per_second > max_characters_per_second:
            issues.append(SubtitleQualityIssue(
                "reading_speed_high", "warning", index,
                f"Reading speed is {characters_per_second:.1f} characters/second; "
                f"limit is {max_characters_per_second:.1f}.",
            ))
        if len(lines) > max_lines:
            issues.append(SubtitleQualityIssue(
                "too_many_lines", "warning", index,
                f"Cue has {len(lines)} lines; maximum is {max_lines}.",
            ))
        longest_line = max((len(line) for line in lines), default=0)
        if longest_line > max_line_characters:
            issues.append(SubtitleQualityIssue(
                "line_too_long", "warning", index,
                f"Longest line has {longest_line} characters; limit is "
                f"{max_line_characters}.",
            ))
        if index < len(segments) and segment.end_ms > segments[index].start_ms:
            issues.append(SubtitleQualityIssue(
                "cue_overlap", "warning", index,
                "This cue overlaps the next cue in time.",
            ))

    return SubtitleQualityReport(
        schema="studio-ai-subtitle-quality/1",
        segment_count=len(segments),
        issue_count=len(issues),
        issues=tuple(issues),
    )
