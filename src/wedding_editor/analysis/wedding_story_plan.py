"""Map evidence-backed wedding events to the approved 20-stage montage scenario.

This is a deterministic planning adapter, not a video classifier. It consumes
validated event observations produced by a future visual/audio classifier and
never guesses labels from shot boundaries or filenames.
"""
from __future__ import annotations

from typing import Any, Mapping

from wedding_editor.analysis.shots_io import ShotsDocument

from wedding_editor.analysis.wedding_events import (
    WeddingEventLabel,
    WeddingEventsDocument,
)
from wedding_editor.core.errors import MediaError

SCENE_BY_LABEL: dict[WeddingEventLabel, str] = {
    WeddingEventLabel.HOME_EXTERIOR: "home_exterior",
    WeddingEventLabel.VENUE_DETAILS: "venue_exterior",
    WeddingEventLabel.PARENTS_INTERVIEW: "parents_interviews",
    WeddingEventLabel.PREPARATION_BRIDE: "couple_preparation_music",
    WeddingEventLabel.PREPARATION_GROOM: "groomsmen_preparation",
    WeddingEventLabel.GROOMSMEN_PREPARATION: "groomsmen_preparation",
    WeddingEventLabel.GROOM_PROCESSION: "groom_groomsmen_cars",
    WeddingEventLabel.BRIDE_HOME_ARRIVAL: "arrival_at_bride_home",
    WeddingEventLabel.BRIDES_FAMILY: "brides_family",
    WeddingEventLabel.BRIDE_DEPARTURE: "bride_departure",
    WeddingEventLabel.CAR_JOURNEY: "wedding_car_journey",
    WeddingEventLabel.COUPLE_PORTRAITS: "couple_portraits",
    WeddingEventLabel.COUPLE_MOMENT: "couple_portraits",
    WeddingEventLabel.WEDDING_VENUE: "venue_exterior",
    WeddingEventLabel.ENTRANCE: "couple_entrance",
    WeddingEventLabel.FIRST_DANCE: "games_and_dancing",
    WeddingEventLabel.GUEST_ARRIVAL: "guest_arrivals",
    WeddingEventLabel.COUPLE_ENTRANCE: "couple_entrance",
    WeddingEventLabel.RECEPTION_OPENING: "reception_opening",
    WeddingEventLabel.GUESTS_AT_TABLES: "guests_at_tables",
    WeddingEventLabel.CONGRATULATIONS: "congratulations",
    WeddingEventLabel.SPEECH: "congratulations",
    WeddingEventLabel.GAMES_AND_DANCING: "games_and_dancing",
    WeddingEventLabel.RECEPTION: "games_and_dancing",
    WeddingEventLabel.CELEBRATION: "games_and_dancing",
    WeddingEventLabel.WEDDING_ENDING: "wedding_ending",
    WeddingEventLabel.FUNNY_MOMENT: "funny_moments",
    WeddingEventLabel.CLOSING: "wedding_ending",
}

AUTO_ASSIGN_CONFIDENCE = 0.85


def build_wedding_story_plan(
    scenario: dict[str, Any],
    event_documents: list[WeddingEventsDocument],
    *,
    known_shot_ids: set[str] | None = None,
    shot_index: Mapping[str, tuple[str, int, int]] | None = None,
    auto_assign_confidence: float = AUTO_ASSIGN_CONFIDENCE,
) -> dict[str, Any]:
    """Build explainable stage assignments from validated event observations."""
    if not 0.0 <= auto_assign_confidence <= 1.0:
        raise ValueError("auto_assign_confidence must be between 0 and 1.")
    scenes = scenario.get("scenes")
    if scenario.get("scenario_id") != "wedding_20_scene_montage" or not isinstance(scenes, list) or len(scenes) != 20:
        raise MediaError("A validated 20-stage wedding scenario is required.")

    scene_ids = {scene["id"] for scene in scenes}
    if len(scene_ids) != 20:
        raise MediaError("Wedding scenario scene IDs must be unique.")

    assignments: list[dict[str, Any]] = []
    review_queue: list[dict[str, Any]] = []
    seen_events: set[str] = set()
    seen_media: set[str] = set()

    for document in event_documents:
        if document.media_id in seen_media:
            raise MediaError(f"Duplicate wedding event document: {document.media_id}")
        seen_media.add(document.media_id)
        for event in document.observations:
            if event.event_id in seen_events:
                raise MediaError(f"Duplicate wedding event ID: {event.event_id}")
            seen_events.add(event.event_id)

            evidence_ids = {item.shot_id for item in event.evidence}
            if shot_index is not None:
                if not evidence_ids.issubset(shot_index):
                    raise MediaError(f"Event {event.event_id} references an unknown shot.")
                for shot_id in evidence_ids:
                    shot_media_id, shot_start, shot_end = shot_index[shot_id]
                    if shot_media_id != event.media_id:
                        raise MediaError(
                            f"Event {event.event_id} evidence shot belongs to another media asset."
                        )
                    if event.start_frame >= shot_end or event.end_frame <= shot_start:
                        raise MediaError(
                            f"Event {event.event_id} frame range does not overlap evidence shot {shot_id}."
                        )
            elif known_shot_ids is None or not evidence_ids.issubset(known_shot_ids):
                raise MediaError(f"Event {event.event_id} references an unknown shot.")
            target_scene = SCENE_BY_LABEL.get(event.label)
            if target_scene is None or target_scene not in scene_ids:
                review_queue.append({
                    "event_id": event.event_id,
                    "media_id": event.media_id,
                    "reason": "no_scene_mapping",
                    "review_required": True,
                })
                continue

            eligible = (
                event.state == "observed"
                and event.confidence >= auto_assign_confidence
                and not event.review_required
                and bool(evidence_ids)
            )
            record = {
                "event_id": event.event_id,
                "media_id": event.media_id,
                "scene_id": target_scene,
                "label": event.label.value,
                "start_frame": event.start_frame,
                "end_frame": event.end_frame,
                "confidence": event.confidence,
                "evidence_shot_ids": sorted(evidence_ids),
                "assignment": "automatic_candidate" if eligible else "manual_review",
                "review_required": not eligible,
            }
            assignments.append(record)
            if not eligible:
                review_queue.append({
                    "event_id": event.event_id,
                    "media_id": event.media_id,
                    "reason": "uncertain_or_below_auto_threshold",
                    "review_required": True,
                })

    return {
        "schema": "studio-ai-wedding-story-plan/1",
        "scenario_id": scenario["scenario_id"],
        "classifier_status": "requires_external_validated_event_observations",
        "automatic_render_allowed": False,
        "auto_assign_confidence": auto_assign_confidence,
        "assignments": assignments,
        "review_queue": review_queue,
        "scene_order": [scene["id"] for scene in sorted(scenes, key=lambda item: item["order"])],
        "source_policy": "read_only",
        "original_media_modified": False,
    }



def build_wedding_shot_index(
    shot_documents: list[ShotsDocument],
) -> dict[str, tuple[str, int, int]]:
    """Build a globally unique shot lookup from validated per-media shot documents."""
    index: dict[str, tuple[str, int, int]] = {}
    seen_media: set[str] = set()
    for document in shot_documents:
        document.validate_invariants()
        if document.media_id in seen_media:
            raise MediaError(f"Duplicate shots document: {document.media_id}")
        seen_media.add(document.media_id)
        for shot in document.shots:
            if shot.id in index:
                raise MediaError(f"Duplicate shot ID across media: {shot.id}")
            index[shot.id] = (shot.media_id, shot.start_frame, shot.end_frame)
    return index
