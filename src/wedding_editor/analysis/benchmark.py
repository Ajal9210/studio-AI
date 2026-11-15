"""Validated, privacy-conscious metadata contracts for human edit benchmarks."""

from __future__ import annotations

import re
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import combinations
from statistics import median
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class BenchmarkCaseManifest(BaseModel):
    """Manifest for one consented benchmark case; contains no media paths."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["human-edit-benchmark/1"]
    case_id: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    profile_id: str = Field(min_length=3, max_length=64, pattern=r"^[a-z][a-z0-9_]+$")
    brief_version: str = Field(min_length=1, max_length=64)
    source_asset_ids: tuple[str, ...] = Field(min_length=1)
    source_hashes: dict[str, str]
    human_edit_id: str = Field(min_length=1, max_length=64)
    ai_edit_id: str = Field(min_length=1, max_length=64)
    reference_editor_id: str | None = Field(default=None, max_length=64)
    tool_version: str = Field(min_length=1, max_length=64)
    profile_config_version: str = Field(min_length=1, max_length=64)
    evaluator_schema: Literal["ai-editor-edit-evaluation/1"]
    created_at: datetime
    consent_status: Literal["granted"]
    retention_until: datetime

    @field_validator("source_asset_ids")
    @classmethod
    def validate_asset_ids(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not item or len(item) > 128 for item in value):
            raise ValueError("Source asset IDs must be non-empty and at most 128 chars.")
        if len(value) != len(set(value)):
            raise ValueError("Source asset IDs must be unique.")
        return value

    @field_validator("source_hashes")
    @classmethod
    def validate_hashes(cls, value: dict[str, str]) -> dict[str, str]:
        for asset_id, digest in value.items():
            if not asset_id or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ValueError("Source hashes must be SHA-256 hex digests keyed by asset ID.")
        return value

    @field_validator("created_at", "retention_until")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include a timezone.")
        return value

    @model_validator(mode="after")
    def validate_case_consistency(self) -> BenchmarkCaseManifest:
        if set(self.source_asset_ids) != set(self.source_hashes):
            raise ValueError("Every source asset must have exactly one source hash.")
        if self.human_edit_id == self.ai_edit_id:
            raise ValueError("Human and AI edit IDs must be distinct.")
        if self.retention_until <= self.created_at:
            raise ValueError("Retention deadline must be later than creation time.")
        return self


class BlindReviewPacket(BaseModel):
    """Reviewer-facing assignment with opaque variant IDs and no AI/human labels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["human-edit-blind-packet/1"]
    assignment_id: str = Field(min_length=16, max_length=64)
    case_id: str = Field(min_length=3, max_length=64)
    profile_id: str = Field(min_length=3, max_length=64)
    variant_a_id: str = Field(min_length=16, max_length=64)
    variant_b_id: str = Field(min_length=16, max_length=64)
    rubric_dimensions: tuple[str, ...] = (
        "brief_profile_fit",
        "story_coherence",
        "shot_relevance",
        "pacing",
        "continuity",
        "visual_quality",
        "audio_quality",
        "emotional_brand_impact",
    )
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def packet_requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Packet timestamp must include a timezone.")
        return value

    @model_validator(mode="after")
    def variant_ids_must_differ(self) -> BlindReviewPacket:
        if self.variant_a_id == self.variant_b_id:
            raise ValueError("Blind variant IDs must be distinct.")
        return self


class BlindReviewIdentityKey(BaseModel):
    """Private reveal key; store separately from reviewer-facing packets."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["human-edit-blind-key/1"]
    assignment_id: str = Field(min_length=16, max_length=64)
    case_id: str = Field(min_length=3, max_length=64)
    variant_a_id: str = Field(min_length=16, max_length=64)
    variant_a_kind: Literal["ai", "human"]
    variant_a_edit_id: str = Field(min_length=1, max_length=64)
    variant_b_id: str = Field(min_length=16, max_length=64)
    variant_b_kind: Literal["ai", "human"]
    variant_b_edit_id: str = Field(min_length=1, max_length=64)
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def key_requires_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Identity key timestamp must include a timezone.")
        return value

    @model_validator(mode="after")
    def key_must_map_opposite_sources(self) -> BlindReviewIdentityKey:
        if self.variant_a_id == self.variant_b_id:
            raise ValueError("Blind variant IDs must be distinct.")
        if self.variant_a_kind == self.variant_b_kind:
            raise ValueError("Identity key must map one AI and one human edit.")
        if self.variant_a_edit_id == self.variant_b_edit_id:
            raise ValueError("AI and human edit IDs must be distinct.")
        return self


def create_blind_review_assignment(
    *,
    case_id: str,
    profile_id: str,
    human_edit_id: str,
    ai_edit_id: str,
    variant_order: Literal["human_first", "ai_first"] | None = None,
    created_at: datetime | None = None,
) -> tuple[BlindReviewPacket, BlindReviewIdentityKey]:
    """Create separate reviewer packet and private AI/human identity key."""
    if not human_edit_id or not ai_edit_id or human_edit_id == ai_edit_id:
        raise ValueError("Human and AI edit IDs must be non-empty and distinct.")
    order = variant_order or secrets.choice(("human_first", "ai_first"))
    if order not in ("human_first", "ai_first"):
        raise ValueError("Variant order must be human_first or ai_first.")
    assignment_id = uuid4().hex
    variant_a_id = f"variant-{uuid4().hex}"
    variant_b_id = f"variant-{uuid4().hex}"
    timestamp = created_at or datetime.now(UTC)

    variant_a_kind: Literal["ai", "human"]
    variant_b_kind: Literal["ai", "human"]
    if order == "human_first":
        variant_a_kind, variant_a_edit_id = "human", human_edit_id
        variant_b_kind, variant_b_edit_id = "ai", ai_edit_id
    else:
        variant_a_kind, variant_a_edit_id = "ai", ai_edit_id
        variant_b_kind, variant_b_edit_id = "human", human_edit_id

    packet = BlindReviewPacket(
        schema_version="human-edit-blind-packet/1",
        assignment_id=assignment_id,
        case_id=case_id,
        profile_id=profile_id,
        variant_a_id=variant_a_id,
        variant_b_id=variant_b_id,
        created_at=timestamp,
    )
    identity_key = BlindReviewIdentityKey(
        schema_version="human-edit-blind-key/1",
        assignment_id=assignment_id,
        case_id=case_id,
        variant_a_id=variant_a_id,
        variant_a_kind=variant_a_kind,
        variant_a_edit_id=variant_a_edit_id,
        variant_b_id=variant_b_id,
        variant_b_kind=variant_b_kind,
        variant_b_edit_id=variant_b_edit_id,
        created_at=timestamp,
    )
    return packet, identity_key


def export_blind_review_packet(packet: BlindReviewPacket) -> str:
    """Serialize only the reviewer-facing packet, never the private identity key."""
    return packet.model_dump_json(indent=2)


def import_blind_review_result(payload: str) -> BlindReviewResult:
    """Validate a reviewer-submitted JSON result against the strict schema."""
    return BlindReviewResult.model_validate_json(payload)


class BlindReviewScores(BaseModel):
    """A/B reviewer scores without revealing which variant is AI-generated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    brief_profile_fit: int = Field(ge=1, le=5)
    story_coherence: int = Field(ge=1, le=5)
    shot_relevance: int = Field(ge=1, le=5)
    pacing: int = Field(ge=1, le=5)
    continuity: int = Field(ge=1, le=5)
    visual_quality: int = Field(ge=1, le=5)
    audio_quality: int = Field(ge=1, le=5)
    emotional_brand_impact: int = Field(ge=1, le=5)


class BlindReviewResult(BaseModel):
    """Blind A/B review record; identity mapping is stored separately."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["human-edit-blind-review/1"]
    case_id: str = Field(min_length=3, max_length=64)
    reviewer_id: str = Field(min_length=1, max_length=64)
    assignment_id: str | None = Field(default=None, min_length=16, max_length=64)
    variant_a_id: str | None = Field(default=None, min_length=16, max_length=64)
    variant_b_id: str | None = Field(default=None, min_length=16, max_length=64)
    variant_a: BlindReviewScores
    variant_b: BlindReviewScores
    overall_preference: Literal["A", "B", "tie"]
    confidence: Literal["low", "medium", "high"]
    low_score_reasons: dict[str, str] = Field(default_factory=dict)
    comments: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def require_reasons_for_low_scores(self) -> BlindReviewResult:
        if (self.variant_a_id is None) != (self.variant_b_id is None):
            raise ValueError("Both blind review variant IDs must be supplied together.")
        if self.assignment_id is not None and self.variant_a_id is None:
            raise ValueError("Assignment ID requires both blind variant IDs.")
        if self.variant_a_id is not None and self.variant_a_id == self.variant_b_id:
            raise ValueError("Blind review variant IDs must be distinct.")
        dimensions = set(BlindReviewScores.model_fields)
        unknown = set(self.low_score_reasons) - dimensions
        if unknown:
            raise ValueError(f"Unknown low-score dimensions: {sorted(unknown)}")
        for variant_name in ("variant_a", "variant_b"):
            scores = getattr(self, variant_name)
            for dimension in dimensions:
                reason = self.low_score_reasons.get(dimension, "").strip()
                if getattr(scores, dimension) <= 2 and not reason:
                    raise ValueError(f"A reason is required for low score: {dimension}")
        return self


def summarize_blind_reviews(
    reviews: Sequence[BlindReviewResult],
) -> dict[str, Any]:
    """Aggregate blind A/B scores and inter-reviewer preference agreement."""
    seen: set[tuple[str, str]] = set()
    preferences: dict[str, list[str]] = {}
    preference_counts = {"A": 0, "B": 0, "tie": 0}
    variants: dict[str, dict[str, list[int]]] = {
        "variant_a": {name: [] for name in BlindReviewScores.model_fields},
        "variant_b": {name: [] for name in BlindReviewScores.model_fields},
    }

    for review in reviews:
        identity = (review.case_id, review.reviewer_id)
        if identity in seen:
            raise ValueError("A reviewer may submit only one review per case.")
        seen.add(identity)
        preferences.setdefault(review.case_id, []).append(review.overall_preference)
        preference_counts[review.overall_preference] += 1
        for variant_name in ("variant_a", "variant_b"):
            scores = getattr(review, variant_name)
            for dimension in BlindReviewScores.model_fields:
                variants[variant_name][dimension].append(getattr(scores, dimension))

    pair_count = 0
    agreement_count = 0
    multi_review_case_count = 0
    for case_preferences in preferences.values():
        pairs = list(combinations(case_preferences, 2))
        if pairs:
            multi_review_case_count += 1
        pair_count += len(pairs)
        agreement_count += sum(left == right for left, right in pairs)

    reviewer_cases: dict[str, dict[str, str]] = {}
    for review in reviews:
        reviewer_cases.setdefault(review.reviewer_id, {})[review.case_id] = (
            review.overall_preference
        )

    reviewer_pair_kappa: list[dict[str, Any]] = []
    valid_kappas: list[float] = []
    categories = ("A", "B", "tie")
    for left_id, right_id in combinations(sorted(reviewer_cases), 2):
        left_cases = reviewer_cases[left_id]
        right_cases = reviewer_cases[right_id]
        shared_cases = sorted(set(left_cases) & set(right_cases))
        if len(shared_cases) < 2:
            kappa = None
        else:
            left_values = [left_cases[case_id] for case_id in shared_cases]
            right_values = [right_cases[case_id] for case_id in shared_cases]
            observed = sum(
                left == right for left, right in zip(left_values, right_values, strict=True)
            ) / len(shared_cases)
            left_marginals = {
                category: left_values.count(category) / len(shared_cases)
                for category in categories
            }
            right_marginals = {
                category: right_values.count(category) / len(shared_cases)
                for category in categories
            }
            expected = sum(
                left_marginals[category] * right_marginals[category]
                for category in categories
            )
            kappa = (
                round((observed - expected) / (1 - expected), 4)
                if expected < 1
                else None
            )
        if kappa is not None:
            valid_kappas.append(kappa)
        reviewer_pair_kappa.append(
            {
                "reviewer_a": left_id,
                "reviewer_b": right_id,
                "shared_case_count": len(shared_cases),
                "cohens_kappa": kappa,
            }
        )

    score_medians = {
        variant: {
            dimension: round(float(median(values)), 2) if values else None
            for dimension, values in dimensions.items()
        }
        for variant, dimensions in variants.items()
    }
    return {
        "schema_version": "human-edit-review-summary/1",
        "review_count": len(reviews),
        "case_count": len(preferences),
        "preference_counts": preference_counts,
        "preference_agreement_ratio": (
            round(agreement_count / pair_count, 4) if pair_count else None
        ),
        "preference_pair_count": pair_count,
        "multi_review_case_count": multi_review_case_count,
        "reviewer_pair_kappa": reviewer_pair_kappa,
        "mean_pairwise_cohens_kappa": (
            round(sum(valid_kappas) / len(valid_kappas), 4) if valid_kappas else None
        ),
        "score_medians": score_medians,
    }


def summarize_blind_reviews_by_profile(
    reviews: Sequence[BlindReviewResult],
    profile_by_case: dict[str, str],
) -> dict[str, Any]:
    """Aggregate reviews independently by the creative profile assigned to each case."""
    case_ids = {review.case_id for review in reviews}
    missing = sorted(case_ids - set(profile_by_case))
    if missing:
        raise ValueError(f"Profile mapping is missing case IDs: {missing}")
    invalid = [
        case_id
        for case_id in case_ids
        if not isinstance(profile_by_case[case_id], str)
        or not profile_by_case[case_id].strip()
    ]
    if invalid:
        raise ValueError(f"Profile IDs must be non-empty for cases: {sorted(invalid)}")

    grouped: dict[str, list[BlindReviewResult]] = {}
    for review in reviews:
        grouped.setdefault(profile_by_case[review.case_id], []).append(review)
    return {
        "schema_version": "human-edit-profile-review-summary/1",
        "profile_count": len(grouped),
        "profiles": {
            profile_id: summarize_blind_reviews(profile_reviews)
            for profile_id, profile_reviews in sorted(grouped.items())
        },
    }


__all__ = [
    "BenchmarkCaseManifest",
    "BlindReviewIdentityKey",
    "BlindReviewPacket",
    "BlindReviewResult",
    "BlindReviewScores",
    "create_blind_review_assignment",
    "export_blind_review_packet",
    "import_blind_review_result",
    "summarize_blind_reviews",
    "summarize_blind_reviews_by_profile",
]
