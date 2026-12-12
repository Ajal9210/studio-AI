from pathlib import Path

import pytest

from wedding_editor.analysis.benchmark import (
    BlindReviewResult,
    create_blind_review_assignment,
)
from wedding_editor.analysis.benchmark_io import (
    load_blind_review_packet,
    reveal_blind_review_identity_key,
    save_blind_review_assignment,
)
from wedding_editor.core.errors import WriteDeniedError


def _assignment():
    return create_blind_review_assignment(
        case_id="synthetic_case_io",
        profile_id="wedding_cinematic",
        human_edit_id="private-human-edit",
        ai_edit_id="private-ai-edit",
        variant_order="ai_first",
    )


def _review(packet, reviewer_id: str) -> BlindReviewResult:
    return BlindReviewResult(
        schema_version="human-edit-blind-review/1",
        case_id=packet.case_id,
        reviewer_id=reviewer_id,
        assignment_id=packet.assignment_id,
        variant_a_id=packet.variant_a_id,
        variant_b_id=packet.variant_b_id,
        variant_a={name: 4 for name in (
            "brief_profile_fit", "story_coherence", "shot_relevance", "pacing",
            "continuity", "visual_quality", "audio_quality", "emotional_brand_impact",
        )},
        variant_b={name: 4 for name in (
            "brief_profile_fit", "story_coherence", "shot_relevance", "pacing",
            "continuity", "visual_quality", "audio_quality", "emotional_brand_impact",
        )},
        overall_preference="A",
        confidence="medium",
    )


def test_save_and_load_packet_uses_separate_private_key_folder(tmp_path: Path) -> None:
    packet, key = _assignment()
    receipt = save_blind_review_assignment(tmp_path, packet, key)
    loaded = load_blind_review_packet(tmp_path, packet.assignment_id)

    assert loaded == packet
    assert "reviewer_packets" in receipt.reviewer_packet_path
    assert "private_identity_keys" in receipt.private_identity_key_path
    assert receipt.commit_manifest_path.endswith(".commit.json")
    packet_text = (tmp_path / receipt.reviewer_packet_path).read_text(encoding="utf-8")
    assert "private-human-edit" not in packet_text
    assert "private-ai-edit" not in packet_text


def test_private_key_stays_locked_until_two_independent_reviews(tmp_path: Path) -> None:
    packet, key = _assignment()
    save_blind_review_assignment(tmp_path, packet, key)
    one_review = [_review(packet, "reviewer-1")]
    with pytest.raises(ValueError, match="enough reviewers"):
        reveal_blind_review_identity_key(tmp_path, packet, one_review)


def test_private_key_reveals_after_two_valid_reviews(tmp_path: Path) -> None:
    packet, key = _assignment()
    save_blind_review_assignment(tmp_path, packet, key)
    reviews = [_review(packet, "reviewer-1"), _review(packet, "reviewer-2")]
    revealed = reveal_blind_review_identity_key(tmp_path, packet, reviews)
    assert revealed == key
    assert revealed.variant_a_kind == "ai"
    assert revealed.variant_b_kind == "human"


def test_private_key_rejects_duplicate_reviewer(tmp_path: Path) -> None:
    packet, key = _assignment()
    save_blind_review_assignment(tmp_path, packet, key)
    reviews = [_review(packet, "same-reviewer"), _review(packet, "same-reviewer")]
    with pytest.raises(ValueError, match="one result"):
        reveal_blind_review_identity_key(tmp_path, packet, reviews)


def test_packet_digest_detects_tampering(tmp_path: Path) -> None:
    packet, key = _assignment()
    receipt = save_blind_review_assignment(tmp_path, packet, key)
    packet_file = tmp_path / receipt.reviewer_packet_path
    packet_file.write_text(packet_file.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="digest mismatch"):
        load_blind_review_packet(tmp_path, packet.assignment_id)


def test_assignment_storage_refuses_overwrite(tmp_path: Path) -> None:
    packet, key = _assignment()
    save_blind_review_assignment(tmp_path, packet, key)
    with pytest.raises(WriteDeniedError):
        save_blind_review_assignment(tmp_path, packet, key)


def test_identity_key_is_not_revealed_for_mismatched_review(tmp_path: Path) -> None:
    packet, key = _assignment()
    save_blind_review_assignment(tmp_path, packet, key)
    reviews = [
        _review(packet, "reviewer-1").model_copy(update={"case_id": "other-case"}),
        _review(packet, "reviewer-2"),
    ]
    with pytest.raises(ValueError, match="does not belong"):
        reveal_blind_review_identity_key(tmp_path, packet, reviews)
