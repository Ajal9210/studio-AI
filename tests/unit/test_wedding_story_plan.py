from __future__ import annotations

import pytest

from wedding_editor.analysis.wedding_events import (
    WeddingEventLabel,
    WeddingEventObservation,
    WeddingEvidence,
    WeddingEventsDocument,
)
from wedding_editor.analysis.wedding_story_plan import build_wedding_story_plan
from wedding_editor.core.errors import MediaError
from wedding_editor.wedding_scenario import load_wedding_scenario


def _document(
    *,
    event_id: str = "event-1",
    label: WeddingEventLabel = WeddingEventLabel.PARENTS_INTERVIEW,
    state: str = "observed",
    confidence: float = 0.96,
    review_required: bool = False,
    evidence: tuple[WeddingEvidence, ...] | None = None,
) -> WeddingEventsDocument:
    event = WeddingEventObservation(
        event_id=event_id,
        media_id="media-1",
        label=label,
        state=state,
        start_frame=100,
        end_frame=200,
        confidence=confidence,
        evidence=evidence if evidence is not None else (
            WeddingEvidence(shot_id="shot-1", modality="visual", note_code="event_context"),
        ),
        review_required=review_required,
    )
    return WeddingEventsDocument(
        media_id="media-1",
        fps_num=25,
        fps_den=1,
        duration_frames=1000,
        observations=(event,),
    )


def test_high_confidence_evidence_backed_event_maps_to_expected_stage() -> None:
    plan = build_wedding_story_plan(
        load_wedding_scenario(), [_document()], known_shot_ids={"shot-1"}
    )
    assert plan["assignments"][0]["scene_id"] == "parents_interviews"
    assert plan["assignments"][0]["assignment"] == "automatic_candidate"
    assert plan["review_queue"] == []
    assert plan["automatic_render_allowed"] is False


def test_low_confidence_event_is_routed_to_manual_review() -> None:
    plan = build_wedding_story_plan(
        load_wedding_scenario(),
        [_document(state="uncertain", confidence=0.42, review_required=True)],
        known_shot_ids={"shot-1"},
    )
    assert plan["assignments"][0]["assignment"] == "manual_review"
    assert plan["review_queue"][0]["reason"] == "uncertain_or_below_auto_threshold"


def test_generic_ceremony_label_is_not_forced_into_wrong_scene() -> None:
    plan = build_wedding_story_plan(
        load_wedding_scenario(),
        [_document(label=WeddingEventLabel.CEREMONY)],
        known_shot_ids={"shot-1"},
    )
    assert plan["assignments"] == []
    assert plan["review_queue"][0]["reason"] == "no_scene_mapping"


def test_unknown_evidence_shot_is_rejected() -> None:
    with pytest.raises(MediaError, match="unknown shot"):
        build_wedding_story_plan(
            load_wedding_scenario(), [_document()], known_shot_ids=set()
        )


def test_duplicate_event_ids_across_documents_are_rejected() -> None:
    first = _document()
    second = WeddingEventsDocument(
        media_id="media-2",
        fps_num=25,
        fps_den=1,
        duration_frames=1000,
        observations=(
            WeddingEventObservation(
                event_id="event-1",
                media_id="media-2",
                label=WeddingEventLabel.CONGRATULATIONS,
                state="observed",
                start_frame=10,
                end_frame=30,
                confidence=0.9,
                evidence=(WeddingEvidence(shot_id="shot-2", modality="audio", note_code="speech"),),
            ),
        ),
    )
    with pytest.raises(MediaError, match="Duplicate wedding event ID"):
        build_wedding_story_plan(
            load_wedding_scenario(), [first, second], known_shot_ids={"shot-1", "shot-2"}
        )



def test_shot_index_rejects_event_outside_evidence_shot_range() -> None:
    with pytest.raises(MediaError, match="does not overlap evidence shot"):
        build_wedding_story_plan(
            load_wedding_scenario(),
            [_document()],
            shot_index={"shot-1": ("media-1", 300, 400)},
        )


def test_shot_index_rejects_evidence_from_another_media_asset() -> None:
    with pytest.raises(MediaError, match="belongs to another media"):
        build_wedding_story_plan(
            load_wedding_scenario(),
            [_document()],
            shot_index={"shot-1": ("media-2", 50, 250)},
        )


def test_shot_index_accepts_matching_media_and_overlapping_frame_range() -> None:
    plan = build_wedding_story_plan(
        load_wedding_scenario(),
        [_document()],
        shot_index={"shot-1": ("media-1", 150, 250)},
    )
    assert plan["assignments"][0]["assignment"] == "automatic_candidate"
