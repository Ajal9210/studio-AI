from __future__ import annotations

import pytest

from wedding_editor.analysis.clip_match_graph import build_clip_match_graph
from wedding_editor.core.errors import MediaError


def _match(a: str, b: str, offset: float, confidence: float = 18.0) -> dict[str, object]:
    return {
        "clip_a": a,
        "clip_b": b,
        "offset_seconds": offset,
        "confidence_db": confidence,
        "status": "ok",
    }


def test_graph_positions_clips_through_pairwise_overlaps() -> None:
    report = build_clip_match_graph(
        ["a", "b", "c"],
        [_match("a", "b", 12.5), _match("b", "c", -3.0), _match("a", "c", 9.5)],
        reference_clip="a",
    )
    assert report["status"] == "verified"
    assert [item["timeline_start_seconds"] for item in report["clips"]] == [0.0, 12.5, 9.5]
    assert report["disconnected_clips"] == []
    assert report["inconsistent_matches"] == []
    assert report["automatic_timeline_alignment"] is False


def test_graph_fails_closed_for_disconnected_clip() -> None:
    report = build_clip_match_graph(["a", "b", "c"], [_match("a", "b", 4.0)], reference_clip="a")
    assert report["status"] == "review_required"
    assert report["disconnected_clips"] == ["c"]
    assert report["clips"][2]["timeline_start_seconds"] is None


def test_graph_detects_inconsistent_cycle() -> None:
    report = build_clip_match_graph(
        ["a", "b", "c"],
        [_match("a", "b", 10.0), _match("b", "c", 5.0), _match("a", "c", 16.0)],
        reference_clip="a",
        max_cycle_error_seconds=0.1,
    )
    assert report["status"] == "review_required"
    assert len(report["inconsistent_matches"]) == 1
    assert report["inconsistent_matches"][0]["error_seconds"] == pytest.approx(-1.0)


def test_graph_rejects_low_confidence_edge() -> None:
    report = build_clip_match_graph(
        ["a", "b"], [_match("a", "b", 4.0, confidence=2.0)], reference_clip="a"
    )
    assert report["status"] == "review_required"
    assert report["rejected_matches"][0]["reason"] == "low_confidence_or_unverified"
    assert report["disconnected_clips"] == ["b"]


def test_graph_rejects_duplicate_or_unknown_pairs() -> None:
    with pytest.raises(MediaError, match="Duplicate pairwise"):
        build_clip_match_graph(
            ["a", "b"], [_match("a", "b", 1.0), _match("b", "a", -1.0)], reference_clip="a"
        )
    with pytest.raises(MediaError, match="unknown clip"):
        build_clip_match_graph(["a"], [_match("a", "missing", 1.0)], reference_clip="a")


def test_graph_rejects_non_finite_offset() -> None:
    with pytest.raises(MediaError, match="invalid offset"):
        build_clip_match_graph(["a", "b"], [_match("a", "b", float("nan"))], reference_clip="a")


def test_graph_handles_disconnected_component_with_its_own_edge() -> None:
    report = build_clip_match_graph(
        ["a", "b", "c", "d"],
        [_match("a", "b", 2.0), _match("c", "d", 3.0)],
        reference_clip="a",
    )
    assert report["status"] == "review_required"
    assert report["disconnected_clips"] == ["c", "d"]
    assert report["cycle_errors"] == [{"clip_a": "a", "clip_b": "b", "error_seconds": 0.0}]
