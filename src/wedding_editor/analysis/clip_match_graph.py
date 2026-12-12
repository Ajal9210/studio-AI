from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from typing import Any

from wedding_editor.core.errors import MediaError

CLIP_MATCH_GRAPH_SCHEMA = "studio-ai-clip-match-graph/1"


def build_clip_match_graph(
    clip_ids: Iterable[str],
    matches: Iterable[Mapping[str, Any]],
    *,
    reference_clip: str,
    min_confidence_db: float = 6.0,
    max_cycle_error_seconds: float = 0.08,
) -> dict[str, Any]:
    """Infer relative clip starts from pairwise audio match evidence."""
    ids = list(clip_ids)
    if not ids or any(not isinstance(item, str) or not item.strip() for item in ids):
        raise MediaError("Clip IDs must be non-empty strings.")
    if len(set(ids)) != len(ids):
        raise MediaError("Clip IDs must be unique.")
    if reference_clip not in ids:
        raise MediaError("Reference clip must exist in clip_ids.")
    if (
        not math.isfinite(min_confidence_db)
        or min_confidence_db < 0
        or not math.isfinite(max_cycle_error_seconds)
        or max_cycle_error_seconds <= 0
    ):
        raise ValueError("Graph thresholds must be finite and positive.")

    adjacency: dict[str, list[tuple[str, float, float]]] = defaultdict(list)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    seen_pairs: set[frozenset[str]] = set()
    for index, raw in enumerate(matches):
        if not isinstance(raw, Mapping):
            raise MediaError(f"Match {index} must be an object.")
        a, b = raw.get("clip_a"), raw.get("clip_b")
        offset, confidence, match_status = (
            raw.get("offset_seconds"),
            raw.get("confidence_db"),
            raw.get("status"),
        )
        if not isinstance(a, str) or not isinstance(b, str) or a not in ids or b not in ids:
            raise MediaError(f"Match {index} references an unknown clip.")
        if a == b:
            raise MediaError(f"Match {index} cannot connect a clip to itself.")
        if (
            isinstance(offset, bool)
            or not isinstance(offset, (int, float))
            or not math.isfinite(offset)
        ):
            raise MediaError(f"Match {index} has an invalid offset.")
        if (
            isinstance(confidence, bool)
            or not isinstance(confidence, (int, float))
            or not math.isfinite(confidence)
        ):
            raise MediaError(f"Match {index} has invalid confidence.")
        pair_key = frozenset((a, b))
        if pair_key in seen_pairs:
            raise MediaError(f"Duplicate pairwise match for {a} and {b}.")
        seen_pairs.add(pair_key)
        item = {
            "clip_a": a,
            "clip_b": b,
            "offset_seconds": float(offset),
            "confidence_db": float(confidence),
        }
        if match_status != "ok" or confidence < min_confidence_db:
            rejected.append(
                {**item, "status": "review_required", "reason": "low_confidence_or_unverified"}
            )
            continue
        accepted.append({**item, "status": "ok"})
        adjacency[a].append((b, float(offset), float(confidence)))
        adjacency[b].append((a, -float(offset), float(confidence)))

    for neighbors in adjacency.values():
        neighbors.sort(key=lambda item: (-item[2], item[0]))
    positions: dict[str, float] = {reference_clip: 0.0}
    queue: deque[str] = deque([reference_clip])
    while queue:
        current = queue.popleft()
        for neighbor, delta, _confidence in adjacency[current]:
            if neighbor not in positions:
                positions[neighbor] = positions[current] + delta
                queue.append(neighbor)
    disconnected = sorted(set(ids) - set(positions))
    cycle_errors = [
        {
            "clip_a": item["clip_a"],
            "clip_b": item["clip_b"],
            "error_seconds": positions[item["clip_a"]]
            + item["offset_seconds"]
            - positions[item["clip_b"]],
        }
        for item in accepted
        if item["clip_a"] in positions and item["clip_b"] in positions
    ]
    inconsistent = [
        item for item in cycle_errors if abs(item["error_seconds"]) > max_cycle_error_seconds
    ]
    status = (
        "verified" if not disconnected and not rejected and not inconsistent else "review_required"
    )
    return {
        "schema": CLIP_MATCH_GRAPH_SCHEMA,
        "status": status,
        "reference_clip": reference_clip,
        "source_policy": "read_only",
        "automatic_timeline_alignment": False,
        "clips": [
            {
                "clip_id": clip_id,
                "timeline_start_seconds": positions.get(clip_id),
                "status": "positioned" if clip_id in positions else "unresolved",
            }
            for clip_id in ids
        ],
        "matches": accepted,
        "rejected_matches": rejected,
        "disconnected_clips": disconnected,
        "cycle_errors": cycle_errors,
        "inconsistent_matches": inconsistent,
        "max_cycle_error_seconds": max_cycle_error_seconds,
    }


__all__ = ["CLIP_MATCH_GRAPH_SCHEMA", "build_clip_match_graph"]
