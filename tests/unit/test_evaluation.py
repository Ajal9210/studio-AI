from __future__ import annotations

import pytest

from wedding_editor.analysis.evaluation import (
    calculate_cut_timing_metrics,
    calculate_ordered_shot_metrics,
    calculate_selection_metrics,
    calculate_source_integrity,
    evaluate_edit,
    evaluate_timeline_structure,
    extract_main_video_signature,
)
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)


def _timeline(*, with_gap: bool = False) -> TimelineV3:
    second_start = 35 if with_gap else 30
    first = VideoClip(
        clip_id="shot-a",
        track_id="v1",
        media_id="camera",
        source_in_frames=0,
        source_out_frames=30,
        source_duration_frames=300,
        source_fps_num=25,
        record_in_frames=0,
        record_out_frames=30,
    )
    second = VideoClip(
        clip_id="shot-b",
        track_id="v1",
        media_id="camera",
        source_in_frames=30,
        source_out_frames=60,
        source_duration_frames=300,
        source_fps_num=25,
        record_in_frames=second_start,
        record_out_frames=second_start + 30,
    )
    tracks = (
        TimelineTrack(
            track_id="v1", media_type="VIDEO", role="MAIN_VIDEO", index=1, name="Main"
        ),
        TimelineTrack(
            track_id="a1",
            media_type="AUDIO",
            role="ORIGINAL_AUDIO",
            index=1,
            name="Camera audio",
        ),
        TimelineTrack(
            track_id="a2", media_type="AUDIO", role="MUSIC", index=2, name="Music"
        ),
    )
    clips: tuple[VideoClip | AudioClip, ...] = (first, second)
    transitions: tuple[TimelineTransition, ...] = ()
    if with_gap:
        # Deliberately bypass the schema's no-gap invariant to test evaluator
        # diagnostics against malformed imported/legacy timeline state.
        return TimelineV3.model_construct(
            sequence=TimelineSequence(fps_num=25, fps_den=1),
            tracks=tracks,
            clips=clips,
            transitions=transitions,
        )
    return TimelineV3(
        sequence=TimelineSequence(fps_num=25, fps_den=1),
        tracks=tracks,
        clips=clips,
        transitions=transitions,
    )


def test_selection_metrics_compare_prediction_to_reference() -> None:
    result = calculate_selection_metrics(
        ["a", "b", "c"],
        ["b", "c", "d"],
    )
    assert result == {
        "predicted_count": 3,
        "reference_count": 3,
        "true_positive_count": 2,
        "precision": 0.6667,
        "recall": 0.6667,
        "f1": 0.6667,
        "jaccard": 0.5,
    }


def test_selection_metrics_handle_both_empty_sets_as_perfect_agreement() -> None:
    result = calculate_selection_metrics([], [])
    assert result["precision"] == 1.0
    assert result["recall"] == 1.0
    assert result["f1"] == 1.0


def test_selection_metrics_reject_duplicate_ids() -> None:
    with pytest.raises(ValueError, match="must be unique"):
        calculate_selection_metrics(["a", "a"], ["a"])


def test_source_integrity_compares_supplied_hashes_only() -> None:
    result = calculate_source_integrity(
        {"camera": "hash-a", "music": "hash-b"},
        {"camera": "hash-a", "music": "hash-c"},
    )
    assert result["checked"] == 2
    assert result["unchanged"] is False
    assert result["changed_media_ids"] == ["music"]


def test_timeline_structure_reports_clean_main_track_and_profile_pacing() -> None:
    profile = load_profile_catalog().get("social_reels")
    timeline = _timeline()
    result = evaluate_timeline_structure(timeline, profile)
    assert result["main_video_clip_count"] == 2
    assert result["main_track_gap_count"] == 0
    assert result["main_track_gap_frames"] == 0
    assert result["unmatched_overlap_count"] == 0
    assert result["transition_overlap_mismatch_count"] == 0
    assert result["pacing_compliance_ratio"] == 1.0
    assert result["missing_profile_track_roles"] == [
        "BROLL",
        "OVERLAY",
        "SFX",
        "TITLE",
        "VOICEOVER",
    ]


def test_timeline_structure_detects_main_track_gap() -> None:
    profile = load_profile_catalog().get("social_reels")
    result = evaluate_timeline_structure(_timeline(with_gap=True), profile)
    assert result["main_track_gap_count"] == 1
    assert result["main_track_gap_frames"] == 5


def test_evaluate_edit_combines_selection_and_source_integrity() -> None:
    profile = load_profile_catalog().get("social_reels")
    report = evaluate_edit(
        _timeline(),
        profile,
        predicted_shot_ids=["a", "b"],
        reference_shot_ids=["b", "c"],
        source_hashes_before={"camera": "same"},
        source_hashes_after={"camera": "same"},
    )
    assert report["schema"] == "ai-editor-edit-evaluation/1"
    assert report["selection"]["f1"] == 0.5
    assert report["source_integrity"]["unchanged"] is True


def test_evaluate_edit_requires_paired_optional_inputs() -> None:
    profile = load_profile_catalog().get("social_reels")
    with pytest.raises(ValueError, match="supplied together"):
        evaluate_edit(_timeline(), profile, predicted_shot_ids=["a"])


def test_ordered_shot_metrics_measure_sequence_order_not_only_membership() -> None:
    result = calculate_ordered_shot_metrics(
        ["shot-a", "shot-c", "shot-b", "shot-d"],
        ["shot-a", "shot-b", "shot-c", "shot-d"],
    )
    assert result["ordered_match_count"] == 3
    assert result["order_similarity"] == 0.75
    assert result["ordered_f1"] == 0.75


def test_ordered_shot_metrics_handle_empty_sequences() -> None:
    assert calculate_ordered_shot_metrics([], [])["order_similarity"] == 1.0
    assert calculate_ordered_shot_metrics(["a"], [])["ordered_precision"] == 0.0


def test_cut_timing_metrics_match_boundaries_with_frame_tolerance() -> None:
    result = calculate_cut_timing_metrics(
        [100, 203, 301],
        [101, 200, 310],
        tolerance_frames=3,
    )
    assert result["matched_cut_count"] == 2
    assert result["unmatched_predicted_count"] == 1
    assert result["unmatched_reference_count"] == 1
    assert result["mean_absolute_error_frames"] == 2.0
    assert result["max_absolute_error_frames"] == 3


def test_cut_timing_metrics_choose_closest_valid_match_when_candidates_overlap() -> None:
    result = calculate_cut_timing_metrics(
        [5],
        [1, 8],
        tolerance_frames=4,
    )
    assert result["matched_cut_count"] == 1
    assert result["mean_absolute_error_frames"] == 3.0


def test_cut_timing_metrics_reject_unsorted_boundaries() -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        calculate_cut_timing_metrics([10, 5], [5, 10])


def test_main_video_signature_extracts_order_and_boundary_frames() -> None:
    signature = extract_main_video_signature(_timeline())
    assert signature == {
        "shot_ids": ["shot-a", "shot-b"],
        "boundary_frames": [30],
    }


def test_evaluate_edit_includes_order_and_cut_metrics() -> None:
    profile = load_profile_catalog().get("social_reels")
    report = evaluate_edit(
        _timeline(),
        profile,
        predicted_ordered_shot_ids=["shot-a", "shot-b"],
        reference_ordered_shot_ids=["shot-b", "shot-a"],
        predicted_cut_frames=[30],
        reference_cut_frames=[31],
        cut_tolerance_frames=1,
    )
    assert report["ordered_shots"]["ordered_match_count"] == 1
    assert report["cut_timing"]["mean_absolute_error_frames"] == 1.0


def test_evaluate_edit_requires_paired_ordered_and_cut_inputs() -> None:
    profile = load_profile_catalog().get("social_reels")
    with pytest.raises(ValueError, match="ordered shot IDs must be supplied together"):
        evaluate_edit(
            _timeline(),
            profile,
            predicted_ordered_shot_ids=["shot-a"],
        )
    with pytest.raises(ValueError, match="cut frames must be supplied together"):
        evaluate_edit(
            _timeline(),
            profile,
            predicted_cut_frames=[30],
        )
