from __future__ import annotations

import pytest
from pydantic import ValidationError

from wedding_editor.core.subtitles import TranscriptDocument, transcript_to_srt


def test_transcript_to_srt_formats_milliseconds_and_long_hours() -> None:
    document = TranscriptDocument.model_validate(
        {
            "schema": "studio-ai-transcript/1",
            "language": "uz",
            "segments": [
                {"start_ms": 3723456, "end_ms": 3725123, "text": "Assalomu alaykum"},
                {
                    "start_ms": 3726000,
                    "end_ms": 3729000,
                    "text": "Xush kelibsiz",
                    "speaker": "Boshlovchi",
                },
            ],
        }
    )

    assert transcript_to_srt(document) == (
        "1\n01:02:03,456 --> 01:02:05,123\nAssalomu alaykum\n\n"
        "2\n01:02:06,000 --> 01:02:09,000\nBoshlovchi: Xush kelibsiz\n"
    )


def test_transcript_rejects_blank_text_and_invalid_time_range() -> None:
    with pytest.raises(ValidationError):
        TranscriptDocument.model_validate(
            {"segments": [{"start_ms": 100, "end_ms": 100, "text": " "}]} 
        )


def test_transcript_rejects_out_of_order_segments() -> None:
    with pytest.raises(ValidationError, match="ordered by start_ms"):
        TranscriptDocument.model_validate(
            {
                "segments": [
                    {"start_ms": 500, "end_ms": 900, "text": "Ikkinchi"},
                    {"start_ms": 100, "end_ms": 400, "text": "Birinchi"},
                ]
            }
        )


def test_transcript_rejects_unknown_schema() -> None:
    with pytest.raises(ValidationError, match="Unsupported transcript schema"):
        TranscriptDocument.model_validate(
            {
                "schema": "studio-ai-transcript/99",
                "segments": [{"start_ms": 0, "end_ms": 1000, "text": "Salom"}],
            }
        )
