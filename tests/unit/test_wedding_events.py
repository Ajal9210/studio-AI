from __future__ import annotations

import pytest
from pydantic import ValidationError

from wedding_editor.analysis.wedding_events import (
    WeddingEventLabel,
    WeddingEventObservation,
    WeddingEventsDocument,
    WeddingEvidence,
)


def _evidence() -> tuple[WeddingEvidence, ...]:
    return (WeddingEvidence(shot_id="shot-001", modality="visual", note_code="ceremony_visual"),)


def test_observed_event_requires_evidence_and_confident_score() -> None:
    event = WeddingEventObservation(
        event_id="event-001",
        media_id="media-001",
        label=WeddingEventLabel.CEREMONY,
        state="observed",
        start_frame=0,
        end_frame=100,
        confidence=0.92,
        evidence=_evidence(),
    )
    assert event.review_required is False


def test_observed_event_without_evidence_is_rejected() -> None:
    with pytest.raises(ValidationError, match="evidence"):
        WeddingEventObservation(
            event_id="event-001",
            media_id="media-001",
            label=WeddingEventLabel.CEREMONY,
            state="observed",
            start_frame=0,
            end_frame=100,
            confidence=0.92,
        )


def test_uncertain_event_must_be_flagged_for_review() -> None:
    event = WeddingEventObservation(
        event_id="event-002",
        media_id="media-001",
        label=WeddingEventLabel.SPEECH,
        state="uncertain",
        start_frame=100,
        end_frame=200,
        confidence=0.54,
        evidence=_evidence(),
        review_required=True,
    )
    assert event.review_required is True


def test_unknown_event_cannot_claim_specific_event_label() -> None:
    with pytest.raises(ValidationError, match="unknown events"):
        WeddingEventObservation(
            event_id="event-003",
            media_id="media-001",
            label=WeddingEventLabel.VOWS,
            state="unknown",
            start_frame=0,
            end_frame=100,
            confidence=0.1,
            review_required=True,
        )


def test_event_document_rejects_ranges_beyond_media_duration() -> None:
    event = WeddingEventObservation(
        event_id="event-001",
        media_id="media-001",
        label=WeddingEventLabel.CEREMONY,
        state="observed",
        start_frame=0,
        end_frame=101,
        confidence=0.9,
        evidence=_evidence(),
    )
    with pytest.raises(ValidationError, match="exceeds media duration"):
        WeddingEventsDocument(
            media_id="media-001",
            fps_num=25,
            fps_den=1,
            duration_frames=100,
            observations=(event,),
        )


def test_event_document_rejects_cross_media_observation() -> None:
    event = WeddingEventObservation(
        event_id="event-001",
        media_id="other-media",
        label=WeddingEventLabel.CEREMONY,
        state="observed",
        start_frame=0,
        end_frame=100,
        confidence=0.9,
        evidence=_evidence(),
    )
    with pytest.raises(ValidationError, match="media_id"):
        WeddingEventsDocument(
            media_id="media-001",
            fps_num=25,
            fps_den=1,
            duration_frames=100,
            observations=(event,),
        )


def test_event_document_rejects_duplicate_event_ids() -> None:
    event = WeddingEventObservation(
        event_id="event-001",
        media_id="media-001",
        label=WeddingEventLabel.CEREMONY,
        state="observed",
        start_frame=0,
        end_frame=100,
        confidence=0.9,
        evidence=_evidence(),
    )
    with pytest.raises(ValidationError, match="duplicate event_id"):
        WeddingEventsDocument(
            media_id="media-001",
            fps_num=25,
            fps_den=1,
            duration_frames=100,
            observations=(event, event),
        )
