"""Resolve pairwise per-file sync measurements into one sequence clock.

Edges use the convention offset_b - offset_a = offset_seconds. Measurements
retain sub-frame precision until the Premiere timeline placement boundary.
The resolver rejects disconnected graphs and inconsistent cycles rather than
guessing a placement for an unobserved split recording.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite
from typing import Literal, Sequence

from .multicam_timeline import SyncAnchor


EdgeStatus = Literal["ok", "review_required", "failed"]


@dataclass(frozen=True, slots=True)
class SyncEdge:
    media_a: str
    media_b: str
    offset_frames: int
    confidence_db: float
    status: EdgeStatus = "ok"
    offset_seconds: float | None = None


def _round_signed_fraction(value: Fraction) -> int:
    sign = 1 if value >= 0 else -1
    absolute = abs(value)
    rounded = (2 * absolute.numerator + absolute.denominator) // (
        2 * absolute.denominator
    )
    return sign * rounded


def resolve_sync_anchors(
    media_ids: Sequence[str],
    edges: Sequence[SyncEdge],
    *,
    reference_media_id: str,
    min_confidence_db: float = 8.0,
    sequence_fps_num: int = 25,
    sequence_fps_den: int = 1,
    consistency_tolerance_frames: int = 1,
) -> tuple[SyncAnchor, ...]:
    """Resolve absolute offsets for all files from a connected sync graph.

    Pairwise measurements are accumulated in seconds. Integer frame positions
    are derived only for the timeline-facing anchor compatibility field.
    """
    ids = set(media_ids)
    if not ids or len(ids) != len(media_ids):
        raise ValueError("Media IDs must be non-empty and unique.")
    if reference_media_id not in ids:
        raise ValueError("Reference media ID is not in the media set.")
    if (
        not isfinite(min_confidence_db)
        or min_confidence_db <= 0
        or sequence_fps_num <= 0
        or sequence_fps_den <= 0
        or consistency_tolerance_frames < 0
    ):
        raise ValueError("Invalid confidence, frame rate, or consistency tolerance.")

    sequence_fps = Fraction(sequence_fps_num, sequence_fps_den)
    graph: dict[str, list[tuple[str, float, float]]] = {
        media_id: [] for media_id in ids
    }
    seen_pairs: set[frozenset[str]] = set()
    validated_edges: list[tuple[SyncEdge, float]] = []
    for edge in edges:
        if edge.media_a not in ids or edge.media_b not in ids:
            raise ValueError("Sync edge references unknown media.")
        if edge.media_a == edge.media_b:
            raise ValueError("Sync edge cannot connect a media file to itself.")
        pair = frozenset((edge.media_a, edge.media_b))
        if pair in seen_pairs:
            raise ValueError("Duplicate pairwise sync edge.")
        seen_pairs.add(pair)
        if not isinstance(edge.offset_frames, int) or isinstance(edge.offset_frames, bool):
            raise ValueError("Pairwise sync offset must be an integer frame count.")
        if not isfinite(edge.confidence_db):
            raise ValueError("Pairwise sync confidence must be finite.")
        if edge.status != "ok" or edge.confidence_db < min_confidence_db:
            raise ValueError(
                f"Pairwise sync is not approved: {edge.media_a} <-> {edge.media_b}."
            )
        delta_seconds = edge.offset_seconds
        if delta_seconds is None:
            delta_seconds = float(Fraction(edge.offset_frames, 1) / sequence_fps)
        if not isfinite(delta_seconds):
            raise ValueError("Pairwise sync offset in seconds must be finite.")
        validated_edges.append((edge, delta_seconds))
        graph[edge.media_a].append(
            (edge.media_b, delta_seconds, edge.confidence_db)
        )
        graph[edge.media_b].append(
            (edge.media_a, -delta_seconds, edge.confidence_db)
        )

    offsets_seconds = {reference_media_id: 0.0}
    confidences = {reference_media_id: float("inf")}
    queue: list[tuple[float, str]] = [(-float("inf"), reference_media_id)]
    while queue:
        negative_confidence, current = heapq.heappop(queue)
        current_confidence = -negative_confidence
        if current_confidence < confidences[current]:
            continue
        for neighbor, delta_seconds, edge_confidence in graph[current]:
            proposed_confidence = min(current_confidence, edge_confidence)
            if proposed_confidence > confidences.get(neighbor, float("-inf")):
                offsets_seconds[neighbor] = offsets_seconds[current] + delta_seconds
                confidences[neighbor] = proposed_confidence
                heapq.heappush(queue, (-proposed_confidence, neighbor))

    tolerance_seconds = float(
        Fraction(consistency_tolerance_frames, 1) / sequence_fps
    )
    for edge, measured_delta in validated_edges:
        resolved_delta = offsets_seconds[edge.media_b] - offsets_seconds[edge.media_a]
        if abs(resolved_delta - measured_delta) > tolerance_seconds + 1e-9:
            raise ValueError(
                "Inconsistent sync cycle: "
                f"{edge.media_a} -> {edge.media_b} measures {measured_delta:.6f}s, "
                f"resolved difference is {resolved_delta:.6f}s."
            )

    disconnected = ids - set(offsets_seconds)
    if disconnected:
        raise ValueError(
            f"Sync graph is disconnected; no safe offset for: {sorted(disconnected)}"
        )

    return tuple(
        SyncAnchor(
            media_id=media_id,
            offset_frames=_round_signed_fraction(
                Fraction(str(offsets_seconds[media_id])) * sequence_fps
            ),
            confidence_db=(
                min_confidence_db
                if media_id == reference_media_id
                else confidences[media_id]
            ),
            status="ok",
            offset_seconds=offsets_seconds[media_id],
        )
        for media_id in sorted(ids)
    )
