"""Resolve pairwise per-file sync measurements into one sequence clock.

Edges use the convention offset_b - offset_a = offset_frames. The resolver
rejects disconnected graphs and inconsistent cycles rather than guessing a
placement for an unobserved split recording.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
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


def resolve_sync_anchors(
    media_ids: Sequence[str],
    edges: Sequence[SyncEdge],
    *,
    reference_media_id: str,
    min_confidence_db: float = 8.0,
    consistency_tolerance_frames: int = 1,
) -> tuple[SyncAnchor, ...]:
    """Resolve absolute offsets for all files from a connected sync graph."""
    ids = set(media_ids)
    if not ids or len(ids) != len(media_ids):
        raise ValueError("Media IDs must be non-empty and unique.")
    if reference_media_id not in ids:
        raise ValueError("Reference media ID is not in the media set.")
    if min_confidence_db <= 0 or consistency_tolerance_frames < 0:
        raise ValueError("Confidence must be positive and tolerance non-negative.")

    graph: dict[str, list[tuple[str, int, float]]] = {media_id: [] for media_id in ids}
    seen_pairs: set[frozenset[str]] = set()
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
        # Store both directions. Each delta means next_offset - current_offset.
        graph[edge.media_a].append((edge.media_b, edge.offset_frames, edge.confidence_db))
        graph[edge.media_b].append((edge.media_a, -edge.offset_frames, edge.confidence_db))

    offsets = {reference_media_id: 0}
    confidences = {reference_media_id: float("inf")}
    queue = deque([reference_media_id])
    while queue:
        current = queue.popleft()
        for neighbor, delta, confidence in sorted(graph[current], key=lambda item: item[0]):
            proposed = offsets[current] + delta
            if neighbor not in offsets:
                offsets[neighbor] = proposed
                confidences[neighbor] = min(confidences[current], confidence)
                queue.append(neighbor)
            elif abs(offsets[neighbor] - proposed) > consistency_tolerance_frames:
                raise ValueError(
                    "Inconsistent sync cycle: "
                    f"{current} -> {neighbor} proposes {proposed}, "
                    f"existing offset is {offsets[neighbor]}."
                )

    disconnected = ids - set(offsets)
    if disconnected:
        raise ValueError(f"Sync graph is disconnected; no safe offset for: {sorted(disconnected)}")

    return tuple(
        SyncAnchor(
            media_id=media_id,
            offset_frames=offsets[media_id],
            confidence_db=confidences[media_id],
            status="ok",
        )
        for media_id in sorted(ids)
    )
