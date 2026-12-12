"""Edit Preservation Engine: retain manual Premiere edits during AI re-runs."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.models import EDL, EDLItem, SequenceSettings


class PremiereClipSnapshot(BaseModel):
    """Single clip captured read-only from Premiere sequence tracks."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    name: str = ""
    media_path: str = ""
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(ge=0.0)
    in_seconds: float = Field(default=0.0, ge=0.0)
    out_seconds: float = Field(default=0.0, ge=0.0)
    disabled: bool = False


class PremiereTrackSnapshot(BaseModel):
    """Track snapshot captured from Premiere Bridge."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    media_type: str
    index: int = Field(ge=1)
    clips: tuple[PremiereClipSnapshot, ...] = ()


class SequenceSnapshot(BaseModel):
    """Full sequence snapshot captured from Premiere Pro."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    sequence_name: str = Field(min_length=1)
    tracks: tuple[PremiereTrackSnapshot, ...] = ()


class PreservedEditReport(BaseModel):
    """Audit summary of manual user edits preserved across AI regeneration."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = Field(default="studio-ai-edit-preservation/1", alias="schema")
    sequence_name: str
    preserved_clip_count: int = Field(ge=0)
    excluded_deleted_count: int = Field(ge=0)
    ai_appended_count: int = Field(ge=0)
    manual_locks: tuple[str, ...] = ()


def _match_media_id(
    clip: PremiereClipSnapshot,
    media_paths: Mapping[str, str | Path],
) -> str | None:
    clip_name = Path(clip.media_path).name.casefold() if clip.media_path else clip.name.casefold()
    for media_id, raw_path in media_paths.items():
        if Path(raw_path).name.casefold() == clip_name or media_id.casefold() == clip_name:
            return media_id
    return None


def merge_with_preserved_edits(
    *,
    ai_edl: EDL,
    previous_ai_edl: EDL | None,
    user_snapshot: SequenceSnapshot,
    media_paths: Mapping[str, str | Path],
) -> tuple[EDL, PreservedEditReport]:
    """Preserve user-adjusted trims/order/deletions when AI re-generates an edit."""
    fps = ai_edl.sequence.fps_float
    user_video_clips: list[PremiereClipSnapshot] = []
    for track in user_snapshot.tracks:
        if track.media_type.upper() == "VIDEO" and track.index == 1:
            user_video_clips.extend(track.clips)

    user_kept_media: list[tuple[str, PremiereClipSnapshot]] = []
    for clip in user_video_clips:
        if clip.disabled:
            continue
        matched_id = _match_media_id(clip, media_paths)
        if matched_id is not None:
            user_kept_media.append((matched_id, clip))

    # Any clip that existed in the prior AI EDL but was removed by user stays deleted
    user_kept_keys = {
        (media_id, round(clip.in_seconds, 2), round(clip.out_seconds, 2))
        for media_id, clip in user_kept_media
    }
    deleted_media_ids: set[str] = set()
    if previous_ai_edl is not None:
        prev_ids = {item.media_id for item in previous_ai_edl.items if item.item_type == "video"}
        kept_ids = {media_id for media_id, _ in user_kept_media}
        deleted_media_ids = prev_ids - kept_ids

    merged_items: list[EDLItem] = []
    locks: list[str] = []
    cursor_frames = 0

    for idx, (media_id, snap) in enumerate(user_kept_media, start=1):
        in_frame = max(0, round(snap.in_seconds * fps))
        out_frame = max(in_frame + 1, round(snap.out_seconds * fps))
        duration = max(1, out_frame - in_frame)
        merged_items.append(
            EDLItem(
                id=f"preserved-{idx:03d}",
                item_type="video",
                media_id=media_id,
                track=1,
                source_in_frame=in_frame,
                source_out_frame=out_frame,
                timeline_in_frame=cursor_frames,
                timeline_out_frame=cursor_frames + duration,
                speed=1.0,
                transition="cut",
                reason="preserved_manual_edit",
            )
        )
        locks.append(f"{media_id}:{in_frame}-{out_frame}")
        cursor_frames += duration

    # Append any genuinely new AI video items not deleted or already kept
    appended = 0
    for item in ai_edl.items:
        if item.item_type != "video":
            continue
        if item.media_id in deleted_media_ids:
            continue
        key = (
            item.media_id,
            round(item.source_in_frame / fps, 2),
            round(item.source_out_frame / fps, 2),
        )
        if key in user_kept_keys or item.media_id in {m for m, _ in user_kept_media}:
            continue
        duration = max(1, item.source_out_frame - item.source_in_frame)
        merged_items.append(
            EDLItem(
                id=item.id,
                item_type="video",
                media_id=item.media_id,
                track=item.track,
                source_in_frame=item.source_in_frame,
                source_out_frame=item.source_out_frame,
                timeline_in_frame=cursor_frames,
                timeline_out_frame=cursor_frames + duration,
                speed=item.speed,
                transition=item.transition,
                reason=f"{item.reason}+ai_merged",
            )
        )
        cursor_frames += duration
        appended += 1

    # Preserve non-video items (e.g. music) from new AI EDL
    for item in ai_edl.items:
        if item.item_type != "video":
            merged_items.append(item)

    seq: SequenceSettings = ai_edl.sequence
    merged_edl = EDL(
        sequence=seq,
        items=tuple(merged_items),
        total_frames=cursor_frames,
    )
    report = PreservedEditReport(
        sequence_name=user_snapshot.sequence_name,
        preserved_clip_count=len(user_kept_media),
        excluded_deleted_count=len(deleted_media_ids),
        ai_appended_count=appended,
        manual_locks=tuple(locks),
    )
    return merged_edl, report


__all__ = [
    "PremiereClipSnapshot",
    "PremiereTrackSnapshot",
    "PreservedEditReport",
    "SequenceSnapshot",
    "merge_with_preserved_edits",
]
