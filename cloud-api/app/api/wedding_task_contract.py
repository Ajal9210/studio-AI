"""Strict metadata-only contract for Wedding creative-plan task creation.

The Cloud API validates this payload before persistence. Free-form text and
unknown fields are rejected so personal content cannot enter the task queue.
"""
from __future__ import annotations

import re
from typing import Any

IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
NOTE_CODES = {"ceremony_visual", "event_context", "speech"}
LABELS = {
    "venue_details", "home_exterior", "parents_interview", "groomsmen_preparation",
    "groom_procession", "bride_home_arrival", "brides_family", "bride_departure",
    "car_journey", "wedding_venue", "couple_entrance", "reception_opening",
    "guests_at_tables", "congratulations", "games_and_dancing", "wedding_ending",
    "funny_moment", "preparation_bride", "preparation_groom", "family_arrival",
    "guest_arrival", "couple_portraits", "couple_moment", "ceremony", "vows",
    "rings", "blessing", "speech", "reaction", "reception", "entrance",
    "first_dance", "celebration", "closing", "other",
}
DOCUMENT_KEYS = {"schema", "media_id", "fps_num", "fps_den", "duration_frames", "observations"}
OBSERVATION_KEYS = {
    "event_id", "media_id", "label", "state", "start_frame", "end_frame",
    "confidence", "evidence", "review_required",
}
EVIDENCE_KEYS = {"shot_id", "modality", "note_code"}


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _positive_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _nonnegative_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def validate_wedding_task_contract(
    task_type: str, profile: str, prompt: str, options: dict[str, Any]
) -> None:
    """Reject anything outside the structured Wedding evidence metadata contract."""
    if task_type != "creative_plan" or profile != "wedding_cinematic":
        return
    if prompt:
        raise ValueError("Wedding creative plans accept structured evidence only; prompt must be empty.")
    if not isinstance(options, dict) or set(options) != {"event_documents", "shot_index"}:
        raise ValueError("Wedding creative-plan options must contain only event_documents and shot_index.")

    documents = options["event_documents"]
    index = options["shot_index"]
    if not isinstance(documents, list) or not 1 <= len(documents) <= 100:
        raise ValueError("Wedding event documents must contain between 1 and 100 records.")
    if not isinstance(index, dict) or not 1 <= len(index) <= 1000:
        raise ValueError("Wedding shot index must contain between 1 and 1000 records.")

    for shot_id, record in index.items():
        if not _identifier(shot_id) or not isinstance(record, (list, tuple)) or len(record) != 3:
            raise ValueError("Wedding shot index record is invalid.")
        media_id, start, end = record
        if not _identifier(media_id) or not _nonnegative_int(start) or not _positive_int(end) or end <= start:
            raise ValueError("Wedding shot index frame range is invalid.")

    total_observations = 0
    for document in documents:
        if not isinstance(document, dict) or set(document) != DOCUMENT_KEYS:
            raise ValueError("Wedding event document contains unsupported fields.")
        if document["schema"] != "studio-ai-wedding-events/1" or not _identifier(document["media_id"]):
            raise ValueError("Wedding event document identity is invalid.")
        if not all(_positive_int(document[key]) for key in ("fps_num", "fps_den", "duration_frames")):
            raise ValueError("Wedding event document timing is invalid.")
        observations = document["observations"]
        if not isinstance(observations, list):
            raise ValueError("Wedding observations must be a list.")
        seen: set[str] = set()
        for event in observations:
            if not isinstance(event, dict) or set(event) != OBSERVATION_KEYS:
                raise ValueError("Wedding observation contains unsupported fields.")
            event_id, media_id = event["event_id"], event["media_id"]
            if not _identifier(event_id) or not _identifier(media_id) or media_id != document["media_id"]:
                raise ValueError("Wedding observation identity is invalid.")
            if event_id in seen:
                raise ValueError("Wedding event identifiers must be unique per document.")
            seen.add(event_id)
            if not isinstance(event["label"], str) or event["label"] not in LABELS or not isinstance(event["state"], str) or event["state"] not in {"observed", "uncertain", "unknown"}:
                raise ValueError("Wedding event classification is invalid.")
            start, end = event["start_frame"], event["end_frame"]
            if not _nonnegative_int(start) or not _positive_int(end) or end <= start or end > document["duration_frames"]:
                raise ValueError("Wedding event frame range is invalid.")
            confidence = event["confidence"]
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
                raise ValueError("Wedding event confidence is invalid.")
            if not isinstance(event["review_required"], bool):
                raise ValueError("Wedding review flag is invalid.")
            evidence = event["evidence"]
            if not isinstance(evidence, list):
                raise ValueError("Wedding evidence must be a list.")
            if event["state"] == "observed" and not evidence:
                raise ValueError("Observed Wedding events require evidence.")
            if event["state"] != "observed" and not event["review_required"]:
                raise ValueError("Uncertain Wedding events require human review.")
            if event["state"] == "observed" and confidence < 0.70:
                raise ValueError("Observed Wedding events require confidence >= 0.70.")
            if event["state"] == "uncertain" and confidence >= 0.70:
                raise ValueError("Uncertain Wedding events require confidence < 0.70.")
            if event["state"] == "unknown" and event["label"] != "other":
                raise ValueError("Unknown Wedding events must use the other label.")
            for item in evidence:
                if not isinstance(item, dict) or set(item) != EVIDENCE_KEYS:
                    raise ValueError("Wedding evidence contains unsupported fields.")
                if not _identifier(item["shot_id"]) or not isinstance(item["modality"], str) or item["modality"] not in {"visual", "audio", "combined", "metadata"}:
                    raise ValueError("Wedding evidence reference is invalid.")
                if not isinstance(item["note_code"], str) or item["note_code"] not in NOTE_CODES:
                    raise ValueError("Wedding evidence note code is not approved.")
                shot = index.get(item["shot_id"])
                if shot is None:
                    raise ValueError("Wedding evidence references an unknown shot.")
                shot_media_id, shot_start, shot_end = shot
                if shot_media_id != media_id:
                    raise ValueError("Wedding evidence shot belongs to another media asset.")
                if start >= shot_end or end <= shot_start:
                    raise ValueError("Wedding event frame range does not overlap its evidence shot.")
        total_observations += len(observations)
    if not 1 <= total_observations <= 1000:
        raise ValueError("Wedding observation count must be between 1 and 1000.")


SCENE_IDS = (
    "home_exterior", "parents_interviews", "couple_preparation_music",
    "groomsmen_preparation", "groom_groomsmen_cars", "arrival_at_bride_home",
    "brides_family", "bride_departure", "wedding_car_journey", "couple_portraits",
    "venue_exterior", "guest_arrivals", "couple_entrance", "reception_opening",
    "guests_at_tables", "congratulations", "games_and_dancing", "wedding_ending",
    "funny_moments", "end_credits",
)
PLAN_KEYS = {
    "schema", "scenario_id", "classifier_status", "automatic_render_allowed",
    "auto_assign_confidence", "assignments", "review_queue", "scene_order",
    "source_policy", "original_media_modified",
}
ASSIGNMENT_KEYS = {
    "event_id", "media_id", "scene_id", "label", "start_frame", "end_frame",
    "confidence", "evidence_shot_ids", "assignment", "review_required",
}
REVIEW_KEYS = {"event_id", "media_id", "reason", "review_required"}


def validate_wedding_task_result(
    task_type: str, profile: str, result: dict[str, Any]
) -> None:
    """Validate the review-only Wedding plan before Cloud persists task completion."""
    if task_type != "creative_plan" or profile != "wedding_cinematic":
        return
    if not isinstance(result, dict) or set(result) != PLAN_KEYS:
        raise ValueError("Wedding result does not match the approved review-plan schema.")
    if (
        result["schema"] != "studio-ai-wedding-story-plan/1"
        or result["scenario_id"] != "wedding_20_scene_montage"
        or result["classifier_status"] != "requires_external_validated_event_observations"
        or result["automatic_render_allowed"] is not False
        or result["source_policy"] != "read_only"
        or result["original_media_modified"] is not False
    ):
        raise ValueError("Wedding result violates the review-only execution policy.")

    threshold = result["auto_assign_confidence"]
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1:
        raise ValueError("Wedding automatic-assignment threshold is invalid.")
    if result["scene_order"] != list(SCENE_IDS):
        raise ValueError("Wedding scene order does not match the canonical 20-stage scenario.")

    assignments = result["assignments"]
    reviews = result["review_queue"]
    if not isinstance(assignments, list) or not isinstance(reviews, list):
        raise ValueError("Wedding assignments and review queue must be lists.")

    assigned: dict[str, dict[str, Any]] = {}
    for item in assignments:
        if not isinstance(item, dict) or set(item) != ASSIGNMENT_KEYS:
            raise ValueError("Wedding scene assignment contains unsupported fields.")
        event_id, media_id = item["event_id"], item["media_id"]
        if not _identifier(event_id) or not _identifier(media_id) or event_id in assigned:
            raise ValueError("Wedding scene assignment identity is invalid or duplicated.")
        if (
            not isinstance(item["scene_id"], str) or item["scene_id"] not in SCENE_IDS
            or not isinstance(item["label"], str) or item["label"] not in LABELS
        ):
            raise ValueError("Wedding scene assignment references an unknown scene or event label.")
        start, end = item["start_frame"], item["end_frame"]
        if not _nonnegative_int(start) or not _positive_int(end) or end <= start:
            raise ValueError("Wedding scene assignment frame range is invalid.")
        confidence = item["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError("Wedding scene assignment confidence is invalid.")
        evidence_ids = item["evidence_shot_ids"]
        if (
            not isinstance(evidence_ids, list) or not evidence_ids
            or any(not _identifier(value) for value in evidence_ids)
            or len(evidence_ids) != len(set(evidence_ids))
        ):
            raise ValueError("Wedding scene assignment requires unique opaque evidence IDs.")
        if not isinstance(item["review_required"], bool):
            raise ValueError("Wedding assignment review flag is invalid.")
        assignment_type = item["assignment"]
        if assignment_type == "automatic_candidate":
            if item["review_required"] or confidence < threshold:
                raise ValueError("Automatic Wedding candidates must meet the confidence threshold.")
        elif assignment_type == "manual_review":
            if not item["review_required"]:
                raise ValueError("Manual Wedding assignments must require human review.")
        else:
            raise ValueError("Wedding assignment type is not approved.")
        assigned[event_id] = item

    reviewed: dict[str, dict[str, Any]] = {}
    for item in reviews:
        if not isinstance(item, dict) or set(item) != REVIEW_KEYS:
            raise ValueError("Wedding review queue contains unsupported fields.")
        event_id, media_id, reason = item["event_id"], item["media_id"], item["reason"]
        if (
            not _identifier(event_id) or not _identifier(media_id)
            or event_id in reviewed or not isinstance(reason, str) or reason not in {
                "no_scene_mapping", "uncertain_or_below_auto_threshold"
            }
            or item["review_required"] is not True
        ):
            raise ValueError("Wedding review queue entry is invalid or duplicated.")
        reviewed[event_id] = item

    for event_id, assignment in assigned.items():
        review = reviewed.get(event_id)
        if assignment["assignment"] == "manual_review":
            if review is None or review["reason"] != "uncertain_or_below_auto_threshold":
                raise ValueError("Manual Wedding assignment is missing its review queue entry.")
        elif review is not None:
            raise ValueError("Automatic Wedding candidate cannot also be in the review queue.")
        if review is not None and review["media_id"] != assignment["media_id"]:
            raise ValueError("Wedding assignment and review entry media identities differ.")

    for event_id, review in reviewed.items():
        if event_id not in assigned and review["reason"] != "no_scene_mapping":
            raise ValueError("Unassigned Wedding review entry has an invalid reason.")
        if event_id in assigned and review["reason"] != "uncertain_or_below_auto_threshold":
            raise ValueError("Mapped Wedding review entry has an invalid reason.")
