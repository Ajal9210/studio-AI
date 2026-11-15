from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from wedding_editor.analysis.benchmark import (
    BenchmarkCaseManifest,
    BlindReviewResult,
    BlindReviewScores,
    create_blind_review_assignment,
    export_blind_review_packet,
    import_blind_review_result,
    summarize_blind_reviews,
    summarize_blind_reviews_by_profile,
)


def _manifest(**overrides: object) -> BenchmarkCaseManifest:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "schema_version": "human-edit-benchmark/1",
        "case_id": "synthetic_case_001",
        "profile_id": "wedding_cinematic",
        "brief_version": "brief-v1",
        "source_asset_ids": ["asset-a", "asset-b"],
        "source_hashes": {"asset-a": "a" * 64, "asset-b": "b" * 64},
        "human_edit_id": "edit-human",
        "ai_edit_id": "edit-ai",
        "reference_editor_id": "editor-01",
        "tool_version": "0.1.0",
        "profile_config_version": "profiles-v1",
        "evaluator_schema": "ai-editor-edit-evaluation/1",
        "created_at": now,
        "consent_status": "granted",
        "retention_until": now + timedelta(days=30),
    }
    payload.update(overrides)
    return BenchmarkCaseManifest.model_validate(payload)


def _scores(**overrides: int) -> BlindReviewScores:
    payload = {name: 4 for name in BlindReviewScores.model_fields}
    payload.update(overrides)
    return BlindReviewScores.model_validate(payload)


def test_manifest_accepts_synthetic_consent_case() -> None:
    manifest = _manifest()
    assert manifest.case_id == "synthetic_case_001"
    assert manifest.consent_status == "granted"


def test_manifest_rejects_hash_mapping_that_does_not_cover_assets() -> None:
    with pytest.raises(ValidationError, match="exactly one source hash"):
        _manifest(source_hashes={"asset-a": "a" * 64})


def test_manifest_rejects_duplicate_asset_ids() -> None:
    with pytest.raises(ValidationError, match="unique"):
        _manifest(source_asset_ids=["asset-a", "asset-a"])


def test_manifest_rejects_non_granted_consent() -> None:
    with pytest.raises(ValidationError):
        _manifest(consent_status="pending")


def test_manifest_rejects_naive_timestamps() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        _manifest(created_at=datetime(2026, 11, 14))


def test_blind_review_accepts_scores_without_identity_mapping() -> None:
    result = BlindReviewResult(
        schema_version="human-edit-blind-review/1",
        case_id="synthetic_case_001",
        reviewer_id="reviewer-01",
        variant_a=_scores(),
        variant_b=_scores(story_coherence=3),
        overall_preference="A",
        confidence="medium",
    )
    assert result.overall_preference == "A"
    assert "ai" not in result.model_dump_json().lower()


def test_blind_review_requires_reason_for_low_score() -> None:
    with pytest.raises(ValidationError, match="reason is required"):
        BlindReviewResult(
            schema_version="human-edit-blind-review/1",
            case_id="synthetic_case_001",
            reviewer_id="reviewer-01",
            variant_a=_scores(visual_quality=2),
            variant_b=_scores(),
            overall_preference="B",
            confidence="high",
        )


def test_blind_review_rejects_score_outside_one_to_five() -> None:
    with pytest.raises(ValidationError):
        _scores(audio_quality=6)


def _review(case_id: str, reviewer_id: str, preference: str) -> BlindReviewResult:
    return BlindReviewResult(
        schema_version="human-edit-blind-review/1",
        case_id=case_id,
        reviewer_id=reviewer_id,
        variant_a=_scores(),
        variant_b=_scores(story_coherence=3),
        overall_preference=preference,
        confidence="medium",
    )


def test_review_summary_reports_medians_preferences_and_agreement() -> None:
    summary = summarize_blind_reviews(
        [
            _review("case-01", "reviewer-1", "A"),
            _review("case-01", "reviewer-2", "A"),
            _review("case-02", "reviewer-1", "B"),
        ]
    )
    assert summary["review_count"] == 3
    assert summary["case_count"] == 2
    assert summary["preference_counts"] == {"A": 2, "B": 1, "tie": 0}
    assert summary["preference_agreement_ratio"] == 1.0
    assert summary["preference_pair_count"] == 1
    assert summary["score_medians"]["variant_b"]["story_coherence"] == 3.0


def test_review_summary_returns_no_agreement_when_no_case_has_review_pair() -> None:
    summary = summarize_blind_reviews([_review("case-01", "reviewer-1", "tie")])
    assert summary["preference_agreement_ratio"] is None
    assert summary["preference_pair_count"] == 0


def test_review_summary_rejects_duplicate_reviewer_for_case() -> None:
    with pytest.raises(ValueError, match="only one review per case"):
        summarize_blind_reviews(
            [
                _review("case-01", "reviewer-1", "A"),
                _review("case-01", "reviewer-1", "B"),
            ]
        )


def test_review_summary_calculates_pairwise_cohens_kappa_for_two_reviewers() -> None:
    reviews = [
        _review("case-01", "reviewer-1", "A"),
        _review("case-02", "reviewer-1", "A"),
        _review("case-03", "reviewer-1", "B"),
        _review("case-04", "reviewer-1", "B"),
        _review("case-01", "reviewer-2", "A"),
        _review("case-02", "reviewer-2", "A"),
        _review("case-03", "reviewer-2", "B"),
        _review("case-04", "reviewer-2", "B"),
    ]
    summary = summarize_blind_reviews(reviews)
    assert summary["reviewer_pair_kappa"][0]["shared_case_count"] == 4
    assert summary["reviewer_pair_kappa"][0]["cohens_kappa"] == 1.0
    assert summary["mean_pairwise_cohens_kappa"] == 1.0


def test_review_summary_returns_undefined_kappa_for_constant_marginals() -> None:
    reviews = [
        _review("case-01", "reviewer-1", "A"),
        _review("case-02", "reviewer-1", "A"),
        _review("case-01", "reviewer-2", "A"),
        _review("case-02", "reviewer-2", "A"),
    ]
    summary = summarize_blind_reviews(reviews)
    assert summary["reviewer_pair_kappa"][0]["cohens_kappa"] is None
    assert summary["mean_pairwise_cohens_kappa"] is None


def test_profile_summary_keeps_profiles_separate() -> None:
    reviews = [
        _review("case-01", "reviewer-1", "A"),
        _review("case-02", "reviewer-1", "B"),
    ]
    summary = summarize_blind_reviews_by_profile(
        reviews,
        {"case-01": "wedding_cinematic", "case-02": "social_reels"},
    )
    assert summary["profile_count"] == 2
    assert summary["profiles"]["wedding_cinematic"]["preference_counts"]["A"] == 1
    assert summary["profiles"]["social_reels"]["preference_counts"]["B"] == 1


def test_profile_summary_rejects_missing_profile_mapping() -> None:
    with pytest.raises(ValueError, match="missing case IDs"):
        summarize_blind_reviews_by_profile(
            [_review("case-01", "reviewer-1", "A")],
            {},
        )


def test_blind_assignment_keeps_identity_key_out_of_reviewer_packet() -> None:
    packet, identity_key = create_blind_review_assignment(
        case_id="synthetic_case_001",
        profile_id="wedding_cinematic",
        human_edit_id="private-human-edit",
        ai_edit_id="private-ai-edit",
        variant_order="human_first",
    )
    packet_json = export_blind_review_packet(packet)
    assert packet.variant_a_id == identity_key.variant_a_id
    assert identity_key.variant_a_kind == "human"
    assert identity_key.variant_b_kind == "ai"
    assert "private-human-edit" not in packet_json
    assert "private-ai-edit" not in packet_json
    assert "variant_a_kind" not in packet_json
    assert "variant_b_kind" not in packet_json


def test_blind_assignment_can_reverse_variant_order_without_changing_opaque_ids() -> None:
    packet, identity_key = create_blind_review_assignment(
        case_id="synthetic_case_002",
        profile_id="social_reels",
        human_edit_id="human-02",
        ai_edit_id="ai-02",
        variant_order="ai_first",
    )
    assert identity_key.variant_a_kind == "ai"
    assert identity_key.variant_b_kind == "human"
    assert packet.variant_a_id.startswith("variant-")


def test_blind_assignment_rejects_same_human_and_ai_edit_id() -> None:
    with pytest.raises(ValueError, match="distinct"):
        create_blind_review_assignment(
            case_id="synthetic_case_003",
            profile_id="social_reels",
            human_edit_id="same",
            ai_edit_id="same",
        )


def test_review_json_import_round_trips_assignment_and_variant_ids() -> None:
    review = _review("case-01", "reviewer-01", "A").model_copy(
        update={
            "assignment_id": "a" * 32,
            "variant_a_id": "variant-" + "a" * 32,
            "variant_b_id": "variant-" + "b" * 32,
        }
    )
    imported = import_blind_review_result(review.model_dump_json())
    assert imported.assignment_id == review.assignment_id
    assert imported.variant_a_id == review.variant_a_id
    assert imported.overall_preference == "A"


def test_review_json_import_rejects_unknown_fields() -> None:
    payload = _review("case-01", "reviewer-01", "A").model_dump()
    payload["unexpected"] = "not allowed"
    with pytest.raises(ValidationError):
        import_blind_review_result(__import__("json").dumps(payload))


def test_blind_assignment_rejects_invalid_variant_order() -> None:
    with pytest.raises(ValueError, match="Variant order"):
        create_blind_review_assignment(
            case_id="synthetic_case_004",
            profile_id="social_reels",
            human_edit_id="human-04",
            ai_edit_id="ai-04",
            variant_order="random",  # type: ignore[arg-type]
        )


def test_review_import_rejects_only_one_variant_id() -> None:
    payload = _review("case-01", "reviewer-01", "A").model_dump()
    payload["assignment_id"] = "a" * 32
    payload["variant_a_id"] = "variant-" + "a" * 32
    with pytest.raises(ValidationError, match="supplied together"):
        import_blind_review_result(__import__("json").dumps(payload))
