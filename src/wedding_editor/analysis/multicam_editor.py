"""Deterministic best-angle cut planning from synchronized camera media.

The planner uses measured per-file sync placements and existing visual quality
scores. It does not claim semantic event understanding or generative editing.
"""
from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.errors import MediaError
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineV3,
    VideoClip,
)

from .media_model import build_media_file
from .shots_io import ShotsDocument


def _round_fraction(value: Fraction) -> int:
    if value < 0:
        raise MediaError("Multicamera edit timing cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _reference_audio_metadata(record: dict[str, Any]) -> dict[str, Any] | None:
    raw_streams = record.get("streams", [])
    if not isinstance(raw_streams, list):
        raise MediaError("Reference camera audio streams must be a list.")
    audio_streams = [
        item for item in raw_streams
        if isinstance(item, dict) and item.get("codec_type") == "audio"
    ]
    if not audio_streams:
        return None
    stream = audio_streams[0]
    try:
        sample_rate = int(stream["sample_rate"])
        if stream.get("duration_ts") not in (None, "", "N/A") and stream.get("time_base"):
            duration_seconds = Fraction(int(stream["duration_ts"])) * Fraction(
                str(stream["time_base"])
            )
        elif stream.get("duration") not in (None, "", "N/A"):
            duration_seconds = Fraction(str(stream["duration"]))
        elif record.get("duration_seconds") not in (None, "", "N/A"):
            duration_seconds = Fraction(str(record["duration_seconds"]))
        else:
            raise ValueError("audio stream duration is missing")
        if stream.get("start_pts") not in (None, "", "N/A") and stream.get("time_base"):
            start_seconds = Fraction(int(stream["start_pts"])) * Fraction(
                str(stream["time_base"])
            )
        elif stream.get("start_time") not in (None, "", "N/A"):
            start_seconds = Fraction(str(stream["start_time"]))
        else:
            start_seconds = Fraction(0)
        if sample_rate <= 0 or duration_seconds <= 0:
            raise ValueError("audio sample rate and duration must be positive")
        if start_seconds != 0:
            raise ValueError("non-zero audio stream start offsets are not yet supported")
        duration_samples = _round_fraction(duration_seconds * sample_rate)
        if duration_samples <= 0:
            raise ValueError("audio stream has no usable samples")
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise MediaError(
            f"Reference camera audio metadata is incomplete: {record.get('relative_path')}",
            hint=str(exc),
        ) from exc
    return {
        "stream_id": "a:1",
        "sample_rate": sample_rate,
        "duration_samples": duration_samples,
    }


def build_ai_multicam_edit_timeline(
    documents: tuple[ShotsDocument, ...],
    quality_report: dict[str, Any],
    sync_report: dict[str, Any],
    media_records: list[dict[str, Any]],
    *,
    profile: CreativeProfile,
    audio_sample_rate: int = 48000,
) -> tuple[TimelineV3, dict[str, Any]]:
    """Select the strongest synchronized camera angle for each timeline span.

    Selected shots are mapped from source-frame time into the measured sync
    sequence clock. Overlapping candidates are compared by their existing
    quality score, with a small continuity preference to avoid needless angle
    changes. Gaps are omitted and the chosen spans are compacted into a
    contiguous MAIN_VIDEO edit. The result is video-only; original audio remains
    available in the separately exported synchronized source-camera sequence.
    """
    if sync_report.get("status") != "synchronized":
        raise MediaError("AI multicamera edit requires a verified synchronized report.")

    raw_files = sync_report.get("files")
    if not isinstance(raw_files, list) or not raw_files:
        raise MediaError("Synchronized report has no file placements.")
    placements: dict[str, dict[str, Any]] = {}
    for item in raw_files:
        if not isinstance(item, dict) or item.get("placement_status") != "placed":
            continue
        media_id = item.get("media_id")
        if not isinstance(media_id, str) or not media_id:
            raise MediaError("Synchronized placement has an invalid media_id.")
        if media_id in placements:
            raise MediaError(f"Duplicate synchronized placement: {media_id}")
        placements[media_id] = item

    records_by_id = {
        str(item["id"]): item
        for item in media_records
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    }
    selected_raw = quality_report.get("selected_shot_ids")
    score_rows = quality_report.get("shots")
    if not isinstance(selected_raw, list) or not selected_raw:
        raise MediaError("Quality report has no selected shots for multicamera editing.")
    if not isinstance(score_rows, list):
        raise MediaError("Quality report has no per-shot quality scores.")
    selected_ids = {str(item) for item in selected_raw}
    scores: dict[str, float] = {}
    for row in score_rows:
        if not isinstance(row, dict):
            continue
        shot_id = row.get("shot_id")
        score = row.get("total")
        if (
            isinstance(shot_id, str)
            and isinstance(score, (int, float))
            and not isinstance(score, bool)
            and math.isfinite(float(score))
        ):
            if not 0.0 <= float(score) <= 1.0:
                raise MediaError(f"Quality score is outside the normalized range: {shot_id}")
            scores[shot_id] = float(score)

    sequence_fps = Fraction(profile.fps_num, profile.fps_den)
    candidates: list[dict[str, Any]] = []
    for document in documents:
        placement = placements.get(document.media_id)
        record = records_by_id.get(document.media_id)
        if placement is None or record is None:
            continue
        if str(record.get("relative_path", "")) != document.relative_path:
            raise MediaError(
                f"Shots document path does not match indexed media: {document.media_id}"
            )
        media = build_media_file(record)
        placement_path = placement.get("path")
        if placement_path is not None and placement_path != document.relative_path:
            raise MediaError(
                f"Sync placement path does not match indexed media: {document.media_id}"
            )
        placement_camera = placement.get("camera")
        if placement_camera is not None and placement_camera != media.camera:
            raise MediaError(
                f"Sync camera label does not match media path: {document.media_id}"
            )
        values = (
            placement.get("src_in_frames"),
            placement.get("src_out_frames"),
            placement.get("rec_in_frames"),
            placement.get("rec_out_frames"),
        )
        if any(not isinstance(value, int) or isinstance(value, bool) for value in values):
            raise MediaError(f"Invalid sync placement timing for {document.media_id}.")
        src_in, src_out, rec_in, rec_out = values
        if (
            src_in < 0
            or rec_in < 0
            or src_out <= src_in
            or rec_out <= rec_in
            or src_out > document.duration_frames
        ):
            raise MediaError(f"Invalid sync placement bounds for {document.media_id}.")
        source_fps = Fraction(document.fps_num, document.fps_den)
        expected_record_duration = (
            Fraction(src_out - src_in) * sequence_fps / source_fps
        )
        actual_record_duration = Fraction(rec_out - rec_in)
        if abs(actual_record_duration - expected_record_duration) >= 1:
            raise MediaError(
                f"Sync placement duration does not match source media for {document.media_id}."
            )
        placement_source_end = src_out
        for shot in document.shots:
            if shot.id not in selected_ids:
                continue
            score = scores.get(shot.id)
            if score is None:
                raise MediaError(f"Selected shot has no quality score: {shot.id}")
            source_start = max(shot.start_frame, src_in)
            source_end = min(shot.end_frame, placement_source_end)
            if source_end <= source_start:
                continue
            global_start = rec_in + _round_fraction(
                Fraction(source_start - src_in) * sequence_fps / source_fps
            )
            global_end = rec_in + _round_fraction(
                Fraction(source_end - src_in) * sequence_fps / source_fps
            )
            global_end = min(global_end, rec_out)
            if global_end <= global_start:
                continue
            candidates.append(
                {
                    "shot_id": shot.id,
                    "media_id": document.media_id,
                    "camera": media.camera,
                    "score": score,
                    "source_start": source_start,
                    "source_end": source_end,
                    "source_fps_num": document.fps_num,
                    "source_fps_den": document.fps_den,
                    "source_duration_frames": document.duration_frames,
                    "global_start": global_start,
                    "global_end": global_end,
                }
            )

    if not candidates:
        raise MediaError("No selected shots overlap verified synchronized placements.")

    boundaries = sorted(
        {
            value
            for candidate in candidates
            for value in (candidate["global_start"], candidate["global_end"])
        }
    )
    minimum_frames = max(1, math.ceil(profile.shot_min_seconds * float(sequence_fps)))
    maximum_frames = max(minimum_frames, math.floor(profile.shot_max_seconds * float(sequence_fps)))
    chosen: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    current_start = 0
    current_end = 0
    reference_id = str(sync_report.get("reference_media_id", ""))

    def finish_current() -> None:
        if current is not None and current_end > current_start:
            chosen.append(
                {
                    **current,
                    "candidate_global_start": current["global_start"],
                    "global_start": current_start,
                    "global_end": current_end,
                }
            )

    for start, end in zip(boundaries, boundaries[1:]):
        if end <= start:
            continue
        covering = [
            candidate
            for candidate in candidates
            if candidate["global_start"] <= start and candidate["global_end"] >= end
        ]
        if not covering:
            finish_current()
            current = None
            continue
        ranked = sorted(
            covering,
            key=lambda candidate: (
                -candidate["score"],
                candidate["media_id"] != reference_id,
                candidate["camera"],
                candidate["shot_id"],
            ),
        )
        best = ranked[0]
        if current is not None:
            current_duration = start - current_start
            current_candidate = next(
                (item for item in covering if item["shot_id"] == current["shot_id"]),
                None,
            )
            if current_candidate is not None:
                alternatives = [
                    item for item in ranked if item["shot_id"] != current["shot_id"]
                ]
                if current_duration >= maximum_frames and alternatives:
                    best = alternatives[0]
                elif (
                    current_duration < minimum_frames
                    or current_candidate["score"] >= best["score"] - 0.03
                ):
                    best = current_candidate
        if current is not None and best["shot_id"] == current["shot_id"]:
            current_end = end
            continue
        finish_current()
        current = best
        current_start = start
        current_end = end

    finish_current()
    if not chosen:
        raise MediaError("Multicamera angle selection produced an empty edit.")

    track = TimelineTrack(
        track_id="ai-edit-main",
        media_type="VIDEO",
        role="MAIN_VIDEO",
        index=1,
        name="AI Selected Camera Cut",
    )
    reference_record = records_by_id.get(reference_id)
    reference_camera = (
        build_media_file(reference_record).camera
        if reference_record is not None
        else None
    )
    reference_audio_sources: list[dict[str, Any]] = []
    audio_metadata_warnings: list[str] = []
    if reference_camera is not None:
        for media_id, placement in placements.items():
            record = records_by_id.get(media_id)
            if record is None or build_media_file(record).camera != reference_camera:
                continue
            try:
                audio_metadata = _reference_audio_metadata(record)
            except MediaError as exc:
                audio_metadata_warnings.append(f"{media_id}: {exc}")
                continue
            if audio_metadata is None:
                continue
            media = build_media_file(record)
            reference_audio_sources.append(
                {
                    **audio_metadata,
                    "media_id": media_id,
                    "source_fps_num": media.fps_num,
                    "source_fps_den": media.fps_den,
                    "src_in_frames": int(placement["src_in_frames"]),
                    "rec_in_frames": int(placement["rec_in_frames"]),
                    "rec_out_frames": int(placement["rec_out_frames"]),
                }
            )
    reference_audio_sources.sort(
        key=lambda item: (item["media_id"] != reference_id, item["media_id"])
    )
    audio_track = (
        TimelineTrack(
            track_id="ai-edit-original-audio",
            media_type="AUDIO",
            role="ORIGINAL_AUDIO",
            index=1,
            name="Reference Camera Original Audio",
        )
        if reference_audio_sources
        else None
    )
    audio_clip_count = 0
    audio_coverage_frames = 0
    clips: list[VideoClip | AudioClip] = []
    decisions: list[dict[str, Any]] = []
    record_cursor = 0
    for index, segment in enumerate(chosen, start=1):
        source_fps = Fraction(
            segment["source_fps_num"],
            segment["source_fps_den"],
        )
        global_start = segment["global_start"]
        global_end = segment["global_end"]
        source_start = segment["source_start"] + _round_fraction(
            Fraction(global_start - segment["candidate_global_start"])
            * source_fps
            / sequence_fps
        )
        source_end = segment["source_start"] + _round_fraction(
            Fraction(global_end - segment["candidate_global_start"])
            * source_fps
            / sequence_fps
        )
        source_end = min(source_end, segment["source_end"])
        if source_end <= source_start:
            continue
        record_duration = _round_fraction(
            Fraction(source_end - source_start) * sequence_fps / source_fps
        )
        if record_duration <= 0:
            continue
        record_end = record_cursor + record_duration
        clip_id = f"ai-camera-cut-{index:04d}"
        video_clip = VideoClip(
            clip_id=clip_id,
            track_id=track.track_id,
            media_id=segment["media_id"],
            source_in_frames=source_start,
            source_out_frames=source_end,
            source_duration_frames=segment["source_duration_frames"],
            source_fps_num=segment["source_fps_num"],
            source_fps_den=segment["source_fps_den"],
            record_in_frames=record_cursor,
            record_out_frames=record_end,
        )
        clips.append(video_clip)
        audio_source = next(
            (
                item for item in reference_audio_sources
                if item["rec_in_frames"] <= global_start
                and item["rec_out_frames"] >= global_end
            ),
            None,
        )
        if audio_track is not None and audio_source is not None:
            audio_sample_rate = int(audio_source["sample_rate"])
            source_fps = Fraction(
                audio_source["source_fps_num"],
                audio_source["source_fps_den"],
            )
            audio_source_in = _round_fraction(
                Fraction(
                    audio_source["src_in_frames"] * audio_sample_rate,
                    1,
                ) / source_fps
                + Fraction(
                    (global_start - audio_source["rec_in_frames"])
                    * audio_sample_rate
                    * profile.fps_den,
                    profile.fps_num,
                )
            )
            audio_source_out = _round_fraction(
                Fraction(
                    audio_source["src_in_frames"] * audio_sample_rate,
                    1,
                ) / source_fps
                + Fraction(
                    (global_end - audio_source["rec_in_frames"])
                    * audio_sample_rate
                    * profile.fps_den,
                    profile.fps_num,
                )
            )
            if (
                audio_source_in < 0
                or audio_source_out > audio_source["duration_samples"]
                or audio_source_out <= audio_source_in
            ):
                raise MediaError(
                    f"Reference audio sample range is invalid for {audio_source['media_id']}."
                )
            clips.append(
                AudioClip(
                    clip_id=f"{clip_id}-original-audio",
                    track_id=audio_track.track_id,
                    media_id=audio_source["media_id"],
                    source_stream_id=audio_source["stream_id"],
                    audio_role="ORIGINAL_AUDIO",
                    source_in_samples=audio_source_in,
                    source_out_samples=audio_source_out,
                    source_duration_samples=audio_source["duration_samples"],
                    source_sample_rate=audio_sample_rate,
                    record_in_frames=record_cursor,
                    record_out_frames=record_end,
                    linked_clip_id=clip_id,
                )
            )
            audio_clip_count += 1
            audio_coverage_frames += record_duration
        decisions.append(
            {
                "clip_id": clip_id,
                "shot_id": segment["shot_id"],
                "media_id": segment["media_id"],
                "camera": segment["camera"],
                "quality_score": segment["score"],
                "sync_start_frame": global_start,
                "sync_end_frame": global_end,
                "source_in_frames": source_start,
                "source_out_frames": source_end,
                "record_in_frames": record_cursor,
                "record_out_frames": record_end,
            }
        )
        record_cursor = record_end

    if not clips:
        raise MediaError("Multicamera edit could not produce valid video clips.")
    timeline_tracks = (
        (track, audio_track)
        if audio_track is not None and audio_clip_count > 0
        else (track,)
    )
    timeline = TimelineV3(
        sequence=TimelineSequence(
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
            audio_sample_rate=audio_sample_rate,
        ),
        tracks=timeline_tracks,
        clips=tuple(clips),
    )
    report = {
        "schema": "studio-ai-camera-cut/1",
        "status": "planned",
        "method": "synchronized_visual_quality_heuristic",
        "semantic_ai_used": False,
        "audio_included": audio_clip_count > 0,
        "audio_policy": (
            "reference_camera_original_audio_linked_per_cut"
            if audio_clip_count == len(decisions)
            else (
                "partial_reference_camera_audio_coverage"
                if audio_clip_count
                else "unavailable_no_reference_audio_stream"
            )
        ),
        "audio_source_media_ids": sorted(
            {clip.media_id for clip in clips if isinstance(clip, AudioClip)}
        ),
        "audio_clip_count": audio_clip_count,
        "audio_coverage_frames": audio_coverage_frames,
        "audio_coverage_ratio": audio_coverage_frames / record_cursor if record_cursor else 0.0,
        "audio_metadata_warnings": audio_metadata_warnings,
        "source_timeline_reference": "premiere/StudioAI_Multicam_Source_Timeline.xml",
        "selected_candidate_count": len(candidates),
        "cut_count": len(decisions),
        "camera_switch_count": sum(
            left["camera"] != right["camera"]
            for left, right in zip(decisions, decisions[1:])
        ),
        "duration_frames": timeline.total_frames,
        "decisions": decisions,
        "human_review_required": True,
    }
    return timeline, report


__all__ = ["build_ai_multicam_edit_timeline"]
