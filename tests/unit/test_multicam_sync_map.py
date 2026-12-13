from __future__ import annotations

import pytest

from wedding_editor.analysis.multicam_sync_map import SyncEdge, resolve_sync_anchors


def test_resolves_offsets_for_split_recordings_across_overlap_graph() -> None:
    anchors = resolve_sync_anchors(
        ["a1", "a2", "b1", "c1"],
        [
            SyncEdge("a1", "b1", 20, 18.0),
            SyncEdge("b1", "a2", 100, 16.0),
            SyncEdge("b1", "c1", -40, 15.0),
        ],
        reference_media_id="a1",
    )
    offsets = {item.media_id: item.offset_frames for item in anchors}
    assert offsets == {"a1": 0, "a2": 120, "b1": 20, "c1": -20}
    assert all(item.confidence_db >= 8.0 for item in anchors)


def test_accepts_cycle_consistent_within_frame_tolerance() -> None:
    anchors = resolve_sync_anchors(
        ["a", "b", "c"],
        [
            SyncEdge("a", "b", 10, 20.0),
            SyncEdge("b", "c", 10, 20.0),
            SyncEdge("a", "c", 21, 18.0),
        ],
        reference_media_id="a",
        consistency_tolerance_frames=1,
    )
    assert {item.media_id: item.offset_frames for item in anchors} == {
        "a": 0, "b": 10, "c": 20
    }


def test_rejects_inconsistent_cycle() -> None:
    with pytest.raises(ValueError, match="Inconsistent sync cycle"):
        resolve_sync_anchors(
            ["a", "b", "c"],
            [
                SyncEdge("a", "b", 10, 20.0),
                SyncEdge("b", "c", 10, 20.0),
                SyncEdge("a", "c", 25, 18.0),
            ],
            reference_media_id="a",
        )


def test_rejects_disconnected_split_recording() -> None:
    with pytest.raises(ValueError, match="disconnected"):
        resolve_sync_anchors(
            ["a", "b", "split-c"],
            [SyncEdge("a", "b", 10, 20.0)],
            reference_media_id="a",
        )


def test_rejects_low_confidence_edge() -> None:
    with pytest.raises(ValueError, match="not approved"):
        resolve_sync_anchors(
            ["a", "b"],
            [SyncEdge("a", "b", 10, 2.0)],
            reference_media_id="a",
        )


def test_rejects_duplicate_pairwise_edges() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        resolve_sync_anchors(
            ["a", "b"],
            [SyncEdge("a", "b", 10, 20.0), SyncEdge("b", "a", -10, 19.0)],
            reference_media_id="a",
        )
