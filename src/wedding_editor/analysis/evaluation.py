"""Offline evaluation metrics for AI edit decisions and V3 timeline structure.

All functions operate on already available metadata. They do not open source
media, render previews, or modify project files.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

from wedding_editor.core.creative_profiles import (
    CreativeProfile,
)
from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_v3 import AudioClip, TimelineV3, VideoClip


def calculate_selection_metrics(
    predicted_shot_ids: Sequence[str],
    reference_shot_ids: Sequence[str],
) -> dict[str, float | int]:
    """Compare selected shot IDs with a human/reference selection."""
    predicted = list(predicted_shot_ids)
    reference = list(reference_shot_ids)
    if any(not isinstance(item, str) or not item for item in (*predicted, *reference)):
        raise ValueError("Shot IDs must be non-empty strings.")
    if len(predicted) != len(set(predicted)):
        raise ValueError("Predicted shot IDs must be unique.")
    if len(reference) != len(set(reference)):
        raise ValueError("Reference shot IDs must be unique.")

    predicted_set = set(predicted)
    reference_set = set(reference)
    true_positive = len(predicted_set & reference_set)
    if not predicted_set and not reference_set:
        precision = recall = f1 = jaccard = 1.0
    else:
        precision = true_positive / len(predicted_set) if predicted_set else 0.0
        recall = true_positive / len(reference_set) if reference_set else 0.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall > 0
            else 0.0
        )
        union = len(predicted_set | reference_set)
        jaccard = true_positive / union if union else 1.0
    return {
        "predicted_count": len(predicted_set),
        "reference_count": len(reference_set),
        "true_positive_count": true_positive,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "jaccard": round(jaccard, 4),
    }



def calculate_ordered_shot_metrics(
    predicted_shot_ids: Sequence[str],
    reference_shot_ids: Sequence[str],
) -> dict[str, float | int]:
    """Compare shot order using longest common subsequence (LCS)."""
    predicted = list(predicted_shot_ids)
    reference = list(reference_shot_ids)
    if any(not isinstance(item, str) or not item for item in (*predicted, *reference)):
        raise ValueError("Shot IDs must be non-empty strings.")

    previous = [0] * (len(reference) + 1)
    for predicted_id in predicted:
        current = [0]
        for index, reference_id in enumerate(reference, start=1):
            if predicted_id == reference_id:
                current.append(previous[index - 1] + 1)
            else:
                current.append(max(previous[index], current[index - 1]))
        previous = current

    lcs_count = previous[-1]
    precision = lcs_count / len(predicted) if predicted else (1.0 if not reference else 0.0)
    recall = lcs_count / len(reference) if reference else (1.0 if not predicted else 0.0)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 1.0
    )
    denominator = max(len(predicted), len(reference))
    return {
        "predicted_count": len(predicted),
        "reference_count": len(reference),
        "ordered_match_count": lcs_count,
        "ordered_precision": round(precision, 4),
        "ordered_recall": round(recall, 4),
        "ordered_f1": round(f1, 4),
        "order_similarity": round(lcs_count / denominator, 4) if denominator else 1.0,
    }


def calculate_cut_timing_metrics(
    predicted_cut_frames: Sequence[int],
    reference_cut_frames: Sequence[int],
    *,
    tolerance_frames: int = 2,
) -> dict[str, float | int | None]:
    """Match ordered edit boundaries within a frame tolerance and report timing error."""
    predicted = list(predicted_cut_frames)
    reference = list(reference_cut_frames)
    if tolerance_frames < 0:
        raise ValueError("Cut timing tolerance cannot be negative.")
    for name, values in (("Predicted", predicted), ("Reference", reference)):
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in values
        ):
            raise ValueError(f"{name} cut frames must be non-negative integers.")
        if any(left >= right for left, right in pairwise(values)):
            raise ValueError(f"{name} cut frames must be strictly increasing.")

    n, m = len(predicted), len(reference)
    scores: list[list[tuple[int, int]]] = [
        [(0, 0) for _ in range(m + 1)] for _ in range(n + 1)
    ]
    actions: list[list[str]] = [["" for _ in range(m + 1)] for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        actions[i][m] = "skip_predicted"
    for j in range(m - 1, -1, -1):
        actions[n][j] = "skip_reference"

    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            candidates = [
                (scores[i + 1][j], "skip_predicted", 0),
                (scores[i][j + 1], "skip_reference", 1),
            ]
            error = abs(predicted[i] - reference[j])
            if error <= tolerance_frames:
                suffix = scores[i + 1][j + 1]
                candidates.append(((suffix[0] + 1, suffix[1] + error), "match", 2))
            best_score, best_action, _ = max(
                candidates,
                key=lambda item: (item[0][0], -item[0][1], item[2]),
            )
            scores[i][j] = best_score
            actions[i][j] = best_action

    matched_errors: list[int] = []
    i = j = 0
    while i < n and j < m:
        action = actions[i][j]
        if action == "match":
            matched_errors.append(predicted[i] - reference[j])
            i += 1
            j += 1
        elif action == "skip_predicted":
            i += 1
        else:
            j += 1

    matched = len(matched_errors)
    precision = matched / n if n else (1.0 if not m else 0.0)
    recall = matched / m if m else (1.0 if not n else 0.0)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 1.0
    )
    absolute_errors = [abs(value) for value in matched_errors]
    return {
        "predicted_cut_count": n,
        "reference_cut_count": m,
        "matched_cut_count": matched,
        "unmatched_predicted_count": n - matched,
        "unmatched_reference_count": m - matched,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "mean_absolute_error_frames": (
            round(sum(absolute_errors) / matched, 4) if matched else None
        ),
        "max_absolute_error_frames": max(absolute_errors) if absolute_errors else None,
        "mean_signed_error_frames": (
            round(sum(matched_errors) / matched, 4) if matched else None
        ),
    }


def extract_main_video_signature(timeline: TimelineV3) -> dict[str, list[str] | list[int]]:
    """Extract ordered MAIN_VIDEO clip IDs and clip-start boundaries from metadata."""
    main_tracks = [track for track in timeline.tracks if track.role == "MAIN_VIDEO"]
    if len(main_tracks) != 1:
        raise MediaError("Signature extraction requires exactly one MAIN_VIDEO track.")
    clips = sorted(
        (
            clip
            for clip in timeline.clips
            if isinstance(clip, VideoClip) and clip.track_id == main_tracks[0].track_id
        ),
        key=lambda clip: (clip.record_in_frames, clip.record_out_frames, clip.clip_id),
    )
    return {
        "shot_ids": [clip.clip_id for clip in clips],
        "boundary_frames": [clip.record_in_frames for clip in clips[1:]],
    }

def calculate_source_integrity(
    before: Mapping[str, str],
    after: Mapping[str, str],
) -> dict[str, Any]:
    """Compare caller-supplied source hashes; this function does not hash files."""
    before_ids = set(before)
    after_ids = set(after)
    common = before_ids & after_ids
    changed = sorted(media_id for media_id in common if before[media_id] != after[media_id])
    missing_before = sorted(after_ids - before_ids)
    missing_after = sorted(before_ids - after_ids)
    unchanged = not changed and not missing_before and not missing_after
    return {
        "checked": len(common),
        "unchanged": unchanged,
        "changed_media_ids": changed,
        "missing_before": missing_before,
        "missing_after": missing_after,
    }


def evaluate_timeline_structure(
    timeline: TimelineV3,
    profile: CreativeProfile,
) -> dict[str, Any]:
    """Measure main-track continuity, transition overlap, pacing and track roles."""
    main_tracks = [track for track in timeline.tracks if track.role == "MAIN_VIDEO"]
    if len(main_tracks) != 1:
        raise MediaError("Evaluation requires exactly one MAIN_VIDEO track.")
    main_track = main_tracks[0]
    main_clips = sorted(
        (
            clip
            for clip in timeline.clips
            if isinstance(clip, VideoClip) and clip.track_id == main_track.track_id
        ),
        key=lambda clip: (clip.record_in_frames, clip.record_out_frames, clip.clip_id),
    )
    if not main_clips:
        raise MediaError("Evaluation requires at least one MAIN_VIDEO clip.")

    gaps: list[int] = []
    overlaps: list[tuple[str, str, int]] = []
    cursor = main_clips[0].record_out_frames
    for previous, current in pairwise(main_clips):
        if current.record_in_frames > cursor:
            gaps.append(current.record_in_frames - cursor)
        elif current.record_in_frames < previous.record_out_frames:
            overlap = previous.record_out_frames - current.record_in_frames
            overlaps.append((previous.clip_id, current.clip_id, overlap))
        cursor = max(cursor, current.record_out_frames)

    transitions = {
        (transition.from_clip_id, transition.to_clip_id): transition
        for transition in timeline.transitions
    }
    overlap_mismatches = 0
    unmatched_overlaps = 0
    for left_id, right_id, overlap in overlaps:
        transition = transitions.get((left_id, right_id))
        if transition is None:
            unmatched_overlaps += 1
        elif transition.duration_frames != overlap:
            overlap_mismatches += 1
    for transition in timeline.transitions:
        left = next(
            (clip for clip in main_clips if clip.clip_id == transition.from_clip_id),
            None,
        )
        right = next(
            (clip for clip in main_clips if clip.clip_id == transition.to_clip_id),
            None,
        )
        if left is None or right is None:
            overlap_mismatches += 1
            continue
        actual_overlap = left.record_out_frames - right.record_in_frames
        if actual_overlap != transition.duration_frames:
            overlap_mismatches += 1

    min_frames = math.ceil(
        profile.shot_min_seconds
        * timeline.sequence.fps_num
        / timeline.sequence.fps_den
    )
    max_frames = math.floor(
        profile.shot_max_seconds
        * timeline.sequence.fps_num
        / timeline.sequence.fps_den
    )
    in_range = sum(
        min_frames <= clip.record_duration_frames <= max_frames
        for clip in main_clips
    )
    video_roles = {
        track.role for track in timeline.tracks if track.media_type == "VIDEO"
    }
    audio_roles = {
        track.role for track in timeline.tracks if track.media_type == "AUDIO"
    }
    actual_roles = video_roles | audio_roles
    missing_roles = sorted(set(profile.timeline_tracks) - actual_roles)

    video_by_id = {
        clip.clip_id: clip
        for clip in timeline.clips
        if isinstance(clip, VideoClip)
    }
    linked_audio_failures = 0
    for clip in timeline.clips:
        if isinstance(clip, AudioClip) and clip.linked_clip_id is not None:
            linked_video = video_by_id.get(clip.linked_clip_id)
            if (
                linked_video is None
                or clip.record_in_frames != linked_video.record_in_frames
                or clip.record_out_frames != linked_video.record_out_frames
            ):
                linked_audio_failures += 1

    return {
        "main_video_clip_count": len(main_clips),
        "main_track_gap_count": len(gaps),
        "main_track_gap_frames": sum(gaps),
        "unmatched_overlap_count": unmatched_overlaps,
        "transition_overlap_mismatch_count": overlap_mismatches,
        "pacing_in_range_count": in_range,
        "pacing_compliance_ratio": round(in_range / len(main_clips), 4),
        "profile_min_shot_frames": min_frames,
        "profile_max_shot_frames": max_frames,
        "missing_profile_track_roles": missing_roles,
        "linked_audio_alignment_failures": linked_audio_failures,
        "duration_frames": timeline.total_frames,
    }


def evaluate_edit(
    timeline: TimelineV3,
    profile: CreativeProfile,
    *,
    predicted_shot_ids: Sequence[str] | None = None,
    reference_shot_ids: Sequence[str] | None = None,
    source_hashes_before: Mapping[str, str] | None = None,
    source_hashes_after: Mapping[str, str] | None = None,
    predicted_ordered_shot_ids: Sequence[str] | None = None,
    reference_ordered_shot_ids: Sequence[str] | None = None,
    predicted_cut_frames: Sequence[int] | None = None,
    reference_cut_frames: Sequence[int] | None = None,
    cut_tolerance_frames: int = 2,
) -> dict[str, Any]:
    """Combine structural, selection and optional source-integrity evidence."""
    if (predicted_shot_ids is None) != (reference_shot_ids is None):
        raise ValueError("Predicted and reference shot IDs must be supplied together.")
    if (source_hashes_before is None) != (source_hashes_after is None):
        raise ValueError("Before and after source hashes must be supplied together.")
    if (predicted_ordered_shot_ids is None) != (reference_ordered_shot_ids is None):
        raise ValueError("Predicted and reference ordered shot IDs must be supplied together.")
    if (predicted_cut_frames is None) != (reference_cut_frames is None):
        raise ValueError("Predicted and reference cut frames must be supplied together.")

    report: dict[str, Any] = {
        "schema": "ai-editor-edit-evaluation/1",
        "profile_id": profile.profile_id,
        "structure": evaluate_timeline_structure(timeline, profile),
    }
    if predicted_shot_ids is not None and reference_shot_ids is not None:
        report["selection"] = calculate_selection_metrics(
            predicted_shot_ids,
            reference_shot_ids,
        )
    if source_hashes_before is not None and source_hashes_after is not None:
        report["source_integrity"] = calculate_source_integrity(
            source_hashes_before,
            source_hashes_after,
        )
    if predicted_ordered_shot_ids is not None and reference_ordered_shot_ids is not None:
        report["ordered_shots"] = calculate_ordered_shot_metrics(
            predicted_ordered_shot_ids,
            reference_ordered_shot_ids,
        )
    if predicted_cut_frames is not None and reference_cut_frames is not None:
        report["cut_timing"] = calculate_cut_timing_metrics(
            predicted_cut_frames,
            reference_cut_frames,
            tolerance_frames=cut_tolerance_frames,
        )
    return report


__all__ = [
    "calculate_cut_timing_metrics",
    "calculate_ordered_shot_metrics",
    "calculate_selection_metrics",
    "calculate_source_integrity",
    "evaluate_edit",
    "evaluate_timeline_structure",
    "extract_main_video_signature",
]

