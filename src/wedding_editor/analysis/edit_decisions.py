"""Deterministic, media-free first-pass edit decisions from validated shot metadata."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from wedding_editor.analysis.edl_builder import build_edl
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema, ShotScore


@dataclass(frozen=True, slots=True)
class ShotDecision:
    """Auditable decision for one detected shot."""

    shot_id: str
    selected: bool
    score: float | None
    duration_seconds: float
    reason: str


@dataclass(frozen=True, slots=True)
class EditDecisionResult:
    """Selected EDL plus a decision record for every available shot."""

    edl: EDL
    decisions: tuple[ShotDecision, ...]
    profile_id: str


def build_edit_decisions(
    documents: Sequence[ShotsDocument],
    scores: Mapping[str, ShotScore],
    profile: CreativeProfile,
    *,
    sequence: EDLSchema | None = None,
    minimum_quality: float = 0.35,
    music_id: str | None = None,
) -> EditDecisionResult:
    """Select usable shots without opening or modifying any media.

    Selection preserves source/document chronology. Missing scores are excluded
    rather than silently treated as good. Duration preferences are reported for
    later editorial refinement; this version does not fabricate trims.
    """
    if not 0.0 <= minimum_quality <= 1.0:
        raise MediaError("minimum_quality must be between 0 and 1.")
    if not documents:
        raise MediaError("At least one validated shots document is required.")

    seen_media: set[str] = set()
    seen_shots: set[str] = set()
    decisions: list[ShotDecision] = []
    selected_ids: list[str] = []
    sequence_schema = sequence or EDLSchema()
    profile_min = profile.shot_min_seconds
    profile_max = profile.shot_max_seconds

    for document in documents:
        document.validate_invariants()
        if document.media_id in seen_media:
            raise MediaError(f"Duplicate media document: {document.media_id}")
        seen_media.add(document.media_id)
        fps = document.fps_num / document.fps_den

        for shot in document.shots:
            if shot.id in seen_shots:
                raise MediaError(f"Duplicate shot ID: {shot.id}")
            seen_shots.add(shot.id)
            duration = shot.duration_frames / fps
            score = scores.get(shot.id)
            if score is None:
                selected = False
                reason = "missing_quality_score"
                numeric_score = None
            elif score.shot_id != shot.id:
                raise MediaError(f"Quality score key does not match shot ID: {shot.id}")
            elif score.total < minimum_quality:
                selected = False
                reason = "below_minimum_quality"
                numeric_score = score.total
            elif duration < profile_min:
                selected = False
                reason = "shorter_than_profile_minimum"
                numeric_score = score.total
            else:
                selected = True
                numeric_score = score.total
                reason = "selected"
                if duration > profile_max:
                    reason = "selected_long_shot_review_recommended"
            decisions.append(
                ShotDecision(
                    shot_id=shot.id,
                    selected=selected,
                    score=numeric_score,
                    duration_seconds=duration,
                    reason=reason,
                )
            )
            if selected:
                selected_ids.append(shot.id)

    if not selected_ids:
        raise MediaError("No shots passed the edit decision rules.")

    edl = build_edl(
        documents,
        selected_shot_ids=selected_ids,
        sequence=sequence_schema,
        music_id=music_id,
    )
    return EditDecisionResult(
        edl=edl,
        decisions=tuple(decisions),
        profile_id=profile.profile_id,
    )
