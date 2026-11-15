"""Deterministic, media-free first-pass edit decisions from validated shot metadata."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping, Sequence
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



def _selection_reason(
    shot_id: str,
    score: float,
    duration: float,
    profile_min: float,
    profile_max: float,
    minimum_quality: float,
    eligible_shot_ids: Collection[str] | None,
) -> tuple[bool, str]:
    if eligible_shot_ids is not None and shot_id not in eligible_shot_ids:
        return False, "below_quality_threshold"
    if score < minimum_quality:
        return False, "below_minimum_quality"
    if duration < profile_min:
        return False, "shorter_than_profile_minimum"
    if duration > profile_max:
        return True, "selected_long_shot_review_recommended"
    return True, "selected"


def build_edit_decisions(
    documents: Sequence[ShotsDocument],
    scores: Mapping[str, ShotScore | float],
    profile: CreativeProfile,
    *,
    sequence: EDLSchema | None = None,
    minimum_quality: float = 0.35,
    music_id: str | None = None,
    eligible_shot_ids: Collection[str] | None = None,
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
            raw_score = scores.get(shot.id)
            if raw_score is None:
                selected = False
                reason = "missing_quality_score"
                numeric_score = None
            elif isinstance(raw_score, ShotScore):
                if raw_score.shot_id != shot.id:
                    raise MediaError(f"Quality score key does not match shot ID: {shot.id}")
                numeric_score = raw_score.total
                selected, reason = _selection_reason(
                    shot.id,
                    numeric_score,
                    duration,
                    profile_min,
                    profile_max,
                    minimum_quality,
                    eligible_shot_ids,
                )
            else:
                if (
                    isinstance(raw_score, bool)
                    or not isinstance(raw_score, (int, float))
                    or not math.isfinite(raw_score)
                    or not 0.0 <= raw_score <= 1.0
                ):
                    raise MediaError(f"Quality score for {shot.id} must be between 0 and 1.")
                numeric_score = float(raw_score)
                selected, reason = _selection_reason(
                    shot.id,
                    numeric_score,
                    duration,
                    profile_min,
                    profile_max,
                    minimum_quality,
                    eligible_shot_ids,
                )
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
