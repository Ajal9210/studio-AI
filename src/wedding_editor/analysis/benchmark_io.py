"""Safe local storage for blind benchmark review artifacts.

Reviewer packets and private identity keys are stored in separate folders.
All writes go through SafeWriter, remain under the configured output root,
and refuse to overwrite existing files.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from wedding_editor.analysis.benchmark import (
    BlindReviewIdentityKey,
    BlindReviewPacket,
    BlindReviewResult,
    export_blind_review_packet,
)
from wedding_editor.core.safe_io import SafeWriter


@dataclass(frozen=True, slots=True)
class BenchmarkStorageReceipt:
    """Relative paths created for one blind-review assignment."""

    reviewer_packet_path: str
    private_identity_key_path: str
    commit_manifest_path: str


def _sha256_text(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _artifact_paths(assignment_id: str) -> tuple[Path, Path, Path]:
    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
    if not assignment_id or any(char not in allowed for char in assignment_id):
        raise ValueError("Assignment ID contains unsafe path characters.")
    return (
        Path("benchmark") / "reviewer_packets" / f"{assignment_id}.json",
        Path("benchmark") / "private_identity_keys" / f"{assignment_id}.json",
        Path("benchmark") / "assignments" / f"{assignment_id}.commit.json",
    )


def save_blind_review_assignment(
    output_root: Path,
    packet: BlindReviewPacket,
    identity_key: BlindReviewIdentityKey,
) -> BenchmarkStorageReceipt:
    """Persist reviewer packet and private key separately; commit marker is written last."""
    if (
        packet.assignment_id != identity_key.assignment_id
        or packet.case_id != identity_key.case_id
        or packet.variant_a_id != identity_key.variant_a_id
        or packet.variant_b_id != identity_key.variant_b_id
    ):
        raise ValueError(
            "Blind packet and private identity key do not describe the same assignment."
        )

    packet_rel, key_rel, commit_rel = _artifact_paths(packet.assignment_id)
    writer = SafeWriter(output_root)
    packet_payload = export_blind_review_packet(packet) + "\n"
    key_payload = identity_key.model_dump_json(indent=2) + "\n"

    # The commit marker is the final publication step. Incomplete writes have
    # no marker and therefore must not be treated as a usable assignment.
    writer.write_text(packet_rel, packet_payload, overwrite=False)
    writer.write_text(key_rel, key_payload, overwrite=False)
    commit_payload = {
        "schema_version": "human-edit-assignment-commit/1",
        "assignment_id": packet.assignment_id,
        "case_id": packet.case_id,
        "reviewer_packet_path": packet_rel.as_posix(),
        "private_identity_key_path": key_rel.as_posix(),
        "reviewer_packet_sha256": _sha256_text(packet_payload),
        "private_identity_key_sha256": _sha256_text(key_payload),
    }
    writer.write_json(commit_rel, commit_payload, overwrite=False)
    return BenchmarkStorageReceipt(
        reviewer_packet_path=packet_rel.as_posix(),
        private_identity_key_path=key_rel.as_posix(),
        commit_manifest_path=commit_rel.as_posix(),
    )


def _read_commit_manifest(
    writer: SafeWriter,
    assignment_id: str,
) -> dict[str, Any]:
    _, _, commit_rel = _artifact_paths(assignment_id)
    commit_path = writer.path(commit_rel)
    payload = json.loads(commit_path.read_text(encoding="utf-8"))
    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != "human-edit-assignment-commit/1"
        or payload.get("assignment_id") != assignment_id
    ):
        raise ValueError("Blind assignment commit manifest is invalid or incomplete.")
    return payload


def load_blind_review_packet(
    output_root: Path,
    assignment_id: str,
) -> BlindReviewPacket:
    """Load only the reviewer packet and verify its committed digest."""
    writer = SafeWriter(output_root)
    manifest = _read_commit_manifest(writer, assignment_id)
    packet_path = writer.path(str(manifest["reviewer_packet_path"]))
    payload = packet_path.read_text(encoding="utf-8")
    if _sha256_text(payload) != manifest.get("reviewer_packet_sha256"):
        raise ValueError("Reviewer packet digest mismatch.")
    packet = BlindReviewPacket.model_validate_json(payload)
    if packet.assignment_id != assignment_id:
        raise ValueError("Reviewer packet assignment ID mismatch.")
    return packet


def reveal_blind_review_identity_key(
    output_root: Path,
    packet: BlindReviewPacket,
    reviews: Sequence[BlindReviewResult],
    *,
    minimum_reviewers: int = 2,
) -> BlindReviewIdentityKey:
    """Reveal the private AI/human mapping only after a complete blind-review gate."""
    if minimum_reviewers < 2:
        raise ValueError("At least two independent reviewers are required.")
    reviewer_ids = [review.reviewer_id for review in reviews]
    if len(set(reviewer_ids)) != len(reviewer_ids):
        raise ValueError("Each reviewer may submit only one result for an assignment.")
    if len(reviewer_ids) < minimum_reviewers:
        raise ValueError("Blind identity key remains locked until enough reviewers submit.")
    for review in reviews:
        if (
            review.case_id != packet.case_id
            or review.assignment_id != packet.assignment_id
            or review.variant_a_id != packet.variant_a_id
            or review.variant_b_id != packet.variant_b_id
        ):
            raise ValueError("Review result does not belong to this blind assignment.")

    writer = SafeWriter(output_root)
    manifest = _read_commit_manifest(writer, packet.assignment_id)
    key_path = writer.path(str(manifest["private_identity_key_path"]))
    payload = key_path.read_text(encoding="utf-8")
    if _sha256_text(payload) != manifest.get("private_identity_key_sha256"):
        raise ValueError("Private identity key digest mismatch.")
    key = BlindReviewIdentityKey.model_validate_json(payload)
    if (
        key.assignment_id != packet.assignment_id
        or key.case_id != packet.case_id
        or key.variant_a_id != packet.variant_a_id
        or key.variant_b_id != packet.variant_b_id
    ):
        raise ValueError("Private identity key does not match the reviewed packet.")
    return key


__all__ = [
    "BenchmarkStorageReceipt",
    "load_blind_review_packet",
    "reveal_blind_review_identity_key",
    "save_blind_review_assignment",
]
