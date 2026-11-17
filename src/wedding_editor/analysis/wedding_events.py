"""Versioned wedding-event observations with explicit evidence and uncertainty.

This contract stores semantic labels and frame ranges only. It deliberately has
no filename, filesystem path, transcript, face identity, or media-byte fields.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

WEDDING_EVENT_SCHEMA = "studio-ai-wedding-events/1"


class WeddingEventLabel(StrEnum):
    VENUE_DETAILS = "venue_details"
    HOME_EXTERIOR = "home_exterior"
    PARENTS_INTERVIEW = "parents_interview"
    GROOMSMEN_PREPARATION = "groomsmen_preparation"
    GROOM_PROCESSION = "groom_procession"
    BRIDE_HOME_ARRIVAL = "bride_home_arrival"
    BRIDES_FAMILY = "brides_family"
    BRIDE_DEPARTURE = "bride_departure"
    CAR_JOURNEY = "car_journey"
    WEDDING_VENUE = "wedding_venue"
    COUPLE_ENTRANCE = "couple_entrance"
    RECEPTION_OPENING = "reception_opening"
    GUESTS_AT_TABLES = "guests_at_tables"
    CONGRATULATIONS = "congratulations"
    GAMES_AND_DANCING = "games_and_dancing"
    WEDDING_ENDING = "wedding_ending"
    FUNNY_MOMENT = "funny_moment"
    PREPARATION_BRIDE = "preparation_bride"
    PREPARATION_GROOM = "preparation_groom"
    FAMILY_ARRIVAL = "family_arrival"
    GUEST_ARRIVAL = "guest_arrival"
    COUPLE_PORTRAITS = "couple_portraits"
    COUPLE_MOMENT = "couple_moment"
    CEREMONY = "ceremony"
    VOWS = "vows"
    RINGS = "rings"
    BLESSING = "blessing"
    SPEECH = "speech"
    REACTION = "reaction"
    RECEPTION = "reception"
    ENTRANCE = "entrance"
    FIRST_DANCE = "first_dance"
    CELEBRATION = "celebration"
    CLOSING = "closing"
    OTHER = "other"


class WeddingEvidence(BaseModel):
    """A reference to a shot and the evidence modality supporting a label."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shot_id: str = Field(min_length=1, max_length=128)
    modality: Literal["visual", "audio", "combined", "metadata"]
    note_code: str = Field(min_length=1, max_length=64)


class WeddingEventObservation(BaseModel):
    """One observed or uncertain event in source-media frame coordinates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: str = Field(min_length=1, max_length=128)
    media_id: str = Field(min_length=1, max_length=128)
    label: WeddingEventLabel
    state: Literal["observed", "uncertain", "unknown"]
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: tuple[WeddingEvidence, ...] = ()
    review_required: bool = False

    @model_validator(mode="after")
    def validate_evidence_and_uncertainty(self) -> WeddingEventObservation:
        if self.end_frame <= self.start_frame:
            raise ValueError("end_frame must be greater than start_frame")
        if self.state == "observed" and not self.evidence:
            raise ValueError("observed events require at least one evidence reference")
        if self.state == "unknown" and self.label is not WeddingEventLabel.OTHER:
            raise ValueError("unknown events must use the 'other' label")
        if self.state != "observed" and not self.review_required:
            raise ValueError("uncertain and unknown events must require review")
        if self.state == "observed" and self.confidence < 0.70:
            raise ValueError("observed events require confidence >= 0.70")
        if self.state == "uncertain" and self.confidence >= 0.70:
            raise ValueError("uncertain events require confidence < 0.70")
        return self


class WeddingEventsDocument(BaseModel):
    """Versioned collection of event observations for one indexed media asset."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema: Literal["studio-ai-wedding-events/1"] = WEDDING_EVENT_SCHEMA
    media_id: str = Field(min_length=1, max_length=128)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    duration_frames: int = Field(gt=0)
    observations: tuple[WeddingEventObservation, ...]

    @model_validator(mode="after")
    def validate_observations(self) -> WeddingEventsDocument:
        seen: set[str] = set()
        for item in self.observations:
            if item.media_id != self.media_id:
                raise ValueError("all observations must reference the document media_id")
            if item.end_frame > self.duration_frames:
                raise ValueError("event range exceeds media duration")
            if item.event_id in seen:
                raise ValueError(f"duplicate event_id: {item.event_id}")
            seen.add(item.event_id)
        return self
