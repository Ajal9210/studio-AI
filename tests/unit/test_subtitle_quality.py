from __future__ import annotations

import math

import pytest

from wedding_editor.core.subtitle_quality import analyze_subtitle_quality
from wedding_editor.core.subtitles import TranscriptDocument


def _document(segments: list[dict[str, object]]) -> TranscriptDocument:
    return TranscriptDocument.model_validate({"segments": segments})


def test_subtitle_quality_reports_reading_speed_and_line_shape() -> None:
    document = _document([
        {
            "start_ms": 0,
            "end_ms": 1000,
            "text": "Bu juda uzun satr bo'lib, belgilangan me'yordan ancha oshib ketadi",
        }
    ])

    report = analyze_subtitle_quality(document, max_characters_per_second=10)

    codes = {issue.code for issue in report.issues}
    assert "reading_speed_high" in codes
    assert "line_too_long" in codes
    assert report.segment_count == 1
    assert report.issue_count == len(report.issues)


def test_subtitle_quality_reports_short_and_long_cues() -> None:
    document = _document([
        {"start_ms": 0, "end_ms": 300, "text": "Tez"},
        {"start_ms": 1000, "end_ms": 9000, "text": "Uzoq"},
    ])

    report = analyze_subtitle_quality(document)

    assert [issue.code for issue in report.issues] == [
        "cue_too_short",
        "cue_too_long",
    ]


def test_subtitle_quality_reports_overlap_without_rewriting_text() -> None:
    document = _document([
        {"start_ms": 0, "end_ms": 1500, "text": "Birinchi"},
        {"start_ms": 1000, "end_ms": 2000, "text": "Ikkinchi"},
    ])

    report = analyze_subtitle_quality(document)

    assert any(issue.code == "cue_overlap" for issue in report.issues)
    assert document.segments[0].text == "Birinchi"


def test_subtitle_quality_accepts_explicit_multiline_cue_within_limits() -> None:
    document = _document([
        {"start_ms": 0, "end_ms": 2500, "text": "Birinchi satr\nIkkinchi satr"}
    ])

    report = analyze_subtitle_quality(document)

    assert report.issues == ()


def test_subtitle_quality_rejects_invalid_thresholds() -> None:
    document = _document([{"start_ms": 0, "end_ms": 1000, "text": "Salom"}])

    with pytest.raises(ValueError, match="finite number"):
        analyze_subtitle_quality(document, max_characters_per_second=0)
    for invalid in (math.nan, math.inf, -math.inf, True):
        with pytest.raises(ValueError, match="finite number"):
            analyze_subtitle_quality(  # type: ignore[arg-type]
                document, max_characters_per_second=invalid
            )


@pytest.mark.parametrize(
    ("parameter", "value", "message"),
    [
        ("min_duration_ms", True, "must be an integer"),
        ("max_duration_ms", 1.5, "must be an integer"),
        ("max_line_characters", False, "must be an integer"),
        ("max_lines", 2.5, "must be an integer"),
    ],
)
def test_subtitle_quality_rejects_non_integer_limits(
    parameter: str, value: object, message: str
) -> None:
    document = _document([{"start_ms": 0, "end_ms": 1000, "text": "Salom"}])

    with pytest.raises(ValueError, match=message):
        analyze_subtitle_quality(document, **{parameter: value})  # type: ignore[arg-type]


def test_subtitle_quality_rejects_inverted_duration_limits() -> None:
    document = _document([{"start_ms": 0, "end_ms": 1000, "text": "Salom"}])

    with pytest.raises(ValueError, match="greater than or equal"):
        analyze_subtitle_quality(document, min_duration_ms=2000, max_duration_ms=1000)
