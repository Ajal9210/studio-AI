from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path, PureWindowsPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.timeline_v3 import ColorLook, TimelineV3, VideoClip
from wedding_editor.render.presets import RenderPreset, RenderTarget, render_target_from_profile

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ResolvedAudioStream(_FrozenModel):
    """Trusted audio-stream metadata; duration excludes its initial timestamp offset."""

    stream_id: str = Field(pattern=r"^a:[0-9]+$")
    sample_rate: int = Field(gt=0)
    channels: int = Field(gt=0, le=8)
    duration_samples: int = Field(gt=0)
    start_offset_samples: int = Field(default=0, ge=0)


class ResolvedAudioAsset(_FrozenModel):
    """Trusted external audio source such as the selected music file."""

    media_id: str = Field(min_length=1)
    source_path: str = Field(min_length=1)
    sha256: str
    audio_streams: tuple[ResolvedAudioStream, ...] = Field(min_length=1)

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return value

    @model_validator(mode="after")
    def validate_audio_streams(self) -> ResolvedAudioAsset:
        stream_ids = [stream.stream_id for stream in self.audio_streams]
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("duplicate audio stream id in audio asset")
        return self

    @field_validator("source_path")
    @classmethod
    def validate_source_path(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("source_path cannot contain a NUL byte")
        windows_path = PureWindowsPath(value)
        native_path = Path(value)
        if not windows_path.is_absolute() and not native_path.is_absolute():
            raise ValueError("source_path must be absolute")
        if ".." in windows_path.parts or ".." in native_path.parts:
            raise ValueError("source_path cannot contain parent traversal")
        if any(char in value for char in ("*", "?", '"', "<", ">", "|")):
            raise ValueError("source_path contains unsupported path characters")
        return value


class RenderAudioInput(_FrozenModel):
    """One source audio stream placed on the output sample timeline."""

    clip_id: str = Field(min_length=1)
    media_id: str = Field(min_length=1)
    input_index: int = Field(ge=0)
    stream_id: str = Field(pattern=r"^a:[0-9]+$")
    role: Literal["ORIGINAL_AUDIO", "MUSIC"]
    source_in_samples: int = Field(ge=0)
    source_out_samples: int = Field(gt=0)
    source_duration_samples: int = Field(gt=0)
    source_sample_rate: int = Field(gt=0)
    record_in_frames: int = Field(ge=0)
    record_out_frames: int = Field(gt=0)
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0, allow_inf_nan=False)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0, allow_inf_nan=False)
    fade_in_frames: int = Field(default=0, ge=0)
    fade_out_frames: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def validate_audio_range(self) -> RenderAudioInput:
        if self.source_out_samples <= self.source_in_samples:
            raise ValueError("audio source out must be greater than source in")
        if self.source_out_samples > self.source_duration_samples:
            raise ValueError("audio source range exceeds indexed duration")
        if self.record_out_frames <= self.record_in_frames:
            raise ValueError("audio record out must be greater than record in")
        if self.fade_in_frames + self.fade_out_frames > (
            self.record_out_frames - self.record_in_frames
        ):
            raise ValueError("audio fades exceed record duration")
        return self


class ResolvedMediaAsset(_FrozenModel):
    """Trusted, previously indexed media identity; validation never opens the path."""

    media_id: str = Field(min_length=1)
    media_type: Literal["VIDEO", "AUDIO"]
    source_path: str = Field(min_length=1)
    sha256: str
    duration_frames: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(default=1, gt=0)
    video_stream_id: str = Field(min_length=1)
    audio_streams: tuple[ResolvedAudioStream, ...] = ()
    color_look: ColorLook | None = None

    @field_validator("sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return value

    @field_validator("source_path")
    @classmethod
    def validate_source_path(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("source_path cannot contain a NUL byte")
        windows_path = PureWindowsPath(value)
        native_path = Path(value)
        if not windows_path.is_absolute() and not native_path.is_absolute():
            raise ValueError("source_path must be absolute")
        if ".." in windows_path.parts or ".." in native_path.parts:
            raise ValueError("source_path cannot contain parent traversal")
        if any(char in value for char in ("*", "?", '"', "<", ">", "|")):
            raise ValueError("source_path contains unsupported path characters")
        return value

    @model_validator(mode="after")
    def validate_streams(self) -> ResolvedMediaAsset:
        stream_ids = [stream.stream_id for stream in self.audio_streams]
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("duplicate audio stream id in trusted media asset")
        if self.media_type == "AUDIO":
            raise ValueError("V1 renderer currently accepts video assets only")
        if not self.video_stream_id.strip():
            raise ValueError("video_stream_id must be non-empty")
        return self


class RenderTransition(_FrozenModel):
    """Validated overlap transition between two adjacent MAIN_VIDEO clips."""

    transition_id: str = Field(min_length=1)
    from_clip_id: str = Field(min_length=1)
    to_clip_id: str = Field(min_length=1)
    kind: Literal["dissolve", "fade_black", "fade_white", "wipe_left", "wipe_right", "whip_pan"] = (
        "dissolve"
    )
    duration_frames: int = Field(gt=0)


class RenderInput(_FrozenModel):
    """One validated MAIN_VIDEO clip mapped to a trusted source asset."""

    clip_id: str
    media_id: str
    source_path: str
    source_sha256: str
    video_stream_id: str
    source_in_frames: int
    source_out_frames: int
    source_fps_num: int
    source_fps_den: int
    record_in_frames: int
    record_out_frames: int
    audio_streams: tuple[ResolvedAudioStream, ...] = ()
    color_look: ColorLook | None = None


class RenderPlan(_FrozenModel):
    """Immutable V1 render plan. It is descriptive and not executable by itself."""

    schema_version: Literal[1] = 1
    profile_id: str
    preset_id: str
    target: RenderTarget
    sequence_fps_num: int
    sequence_fps_den: int
    total_frames: int
    inputs: tuple[RenderInput, ...]
    audio_assets: tuple[ResolvedAudioAsset, ...] = ()
    audio_inputs: tuple[RenderAudioInput, ...] = ()
    transitions: tuple[RenderTransition, ...] = ()
    target_lufs: float | None = Field(default=None, ge=-30.0, le=-5.0, allow_inf_nan=False)


class RenderJob(_FrozenModel):
    """A planned output destination; construction does not create or overwrite it."""

    job_id: str = Field(min_length=1)
    plan: RenderPlan
    output_path: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_output_path(self) -> RenderJob:
        windows_path = PureWindowsPath(self.output_path)
        native_path = Path(self.output_path)
        if not windows_path.is_absolute() and not native_path.is_absolute():
            raise ValueError("output_path must be absolute")
        if ".." in windows_path.parts or ".." in native_path.parts:
            raise ValueError("output_path cannot contain parent traversal")
        expected_suffix = ".mov" if self.plan.preset_id == "prores_422_hq_master" else ".mp4"
        if Path(self.output_path).suffix.lower() != expected_suffix:
            raise ValueError(f"output_path must use {expected_suffix} for this preset")
        output_identity = str(windows_path).casefold()
        source_identities = {
            str(PureWindowsPath(item.source_path)).casefold() for item in self.plan.inputs
        } | {str(PureWindowsPath(item.source_path)).casefold() for item in self.plan.audio_assets}
        if output_identity in source_identities:
            raise ValueError("output_path cannot overwrite a source media path")
        return self


class RenderPreflightReport(_FrozenModel):
    """Fail-closed result of metadata-only render preflight."""

    ready: bool
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    plan: RenderPlan | None = None


def build_render_preflight(
    timeline: TimelineV3,
    profile: CreativeProfile,
    preset: RenderPreset,
    trusted_media_index: Mapping[str, ResolvedMediaAsset],
    *,
    allow_transitions: bool = False,
    target_lufs: float | None = None,
) -> RenderPreflightReport:
    """Build a pure, fail-closed MAIN_VIDEO plan with optional xfade transitions.

    No media file is opened, hashed, copied, or rendered. The supplied index is
    treated as trusted metadata and every enabled clip must resolve through it.
    """
    blockers: list[str] = []
    if (
        timeline.sequence.width != profile.width
        or timeline.sequence.height != profile.height
        or timeline.sequence.fps_num != profile.fps_num
        or timeline.sequence.fps_den != profile.fps_den
    ):
        blockers.append("sequence_profile_mismatch")

    active_tracks = {track.track_id: track for track in timeline.tracks if track.enabled}
    main_tracks = [track for track in active_tracks.values() if track.role == "MAIN_VIDEO"]
    if len(main_tracks) != 1:
        blockers.append("exactly_one_enabled_main_video_track_required")
    for track in active_tracks.values():
        if track.role != "MAIN_VIDEO":
            blockers.append(f"unsupported_enabled_track:{track.track_id}:{track.role}")

    if timeline.transitions and not allow_transitions:
        blockers.append("transitions_not_supported_in_render_v1")

    active_video_clips = [
        clip
        for clip in timeline.clips
        if isinstance(clip, VideoClip) and clip.enabled and clip.track_id in active_tracks
    ]
    main_video_clips = sorted(
        (clip for clip in active_video_clips if active_tracks[clip.track_id].role == "MAIN_VIDEO"),
        key=lambda item: (item.record_in_frames, item.clip_id),
    )
    transition_map = {
        (item.from_clip_id, item.to_clip_id): item for item in timeline.transitions
    }
    supported_kinds = {"dissolve", "fade_black", "fade_white", "wipe_left", "wipe_right", "whip_pan"}
    render_transitions: list[RenderTransition] = []
    if not main_video_clips:
        blockers.append("no_enabled_main_video_clips")
    else:
        if main_video_clips[0].record_in_frames != 0:
            blockers.append(f"main_video_gap_or_overlap:{main_video_clips[0].clip_id}")
        for idx in range(1, len(main_video_clips)):
            prev_clip = main_video_clips[idx - 1]
            curr_clip = main_video_clips[idx]
            pair_tr = transition_map.get((prev_clip.clip_id, curr_clip.clip_id))
            if allow_transitions and pair_tr is not None:
                overlap = prev_clip.record_out_frames - curr_clip.record_in_frames
                if overlap != pair_tr.duration_frames or overlap <= 0:
                    blockers.append(f"main_video_transition_overlap_mismatch:{curr_clip.clip_id}")
                elif pair_tr.kind not in supported_kinds:
                    blockers.append(f"unsupported_transition_kind:{pair_tr.kind}")
                else:
                    render_transitions.append(
                        RenderTransition(
                            transition_id=pair_tr.transition_id,
                            from_clip_id=pair_tr.from_clip_id,
                            to_clip_id=pair_tr.to_clip_id,
                            kind=pair_tr.kind,  # type: ignore[arg-type]
                            duration_frames=pair_tr.duration_frames,
                        )
                    )
            elif curr_clip.record_in_frames != prev_clip.record_out_frames:
                blockers.append(f"main_video_gap_or_overlap:{curr_clip.clip_id}")
        if allow_transitions and len(render_transitions) != len(timeline.transitions):
            blockers.append("transition_clip_pair_not_adjacent")

    inputs: list[RenderInput] = []
    for clip in main_video_clips:
        if clip.opacity != 1.0:
            blockers.append(f"unsupported_clip_opacity:{clip.clip_id}")
        asset = trusted_media_index.get(clip.media_id)
        if asset is None:
            blockers.append(f"media_id_not_resolved:{clip.media_id}")
            continue
        if asset.media_id != clip.media_id:
            blockers.append(f"media_index_identity_mismatch:{clip.media_id}")
            continue
        if asset.media_type != "VIDEO":
            blockers.append(f"media_type_mismatch:{clip.media_id}")
            continue
        if clip.source_out_frames > asset.duration_frames:
            blockers.append(f"source_range_exceeds_indexed_duration:{clip.clip_id}")
            continue
        if (clip.source_fps_num, clip.source_fps_den) != (asset.fps_num, asset.fps_den):
            blockers.append(f"source_frame_rate_mismatch:{clip.clip_id}")
            continue
        inputs.append(
            RenderInput(
                clip_id=clip.clip_id,
                media_id=clip.media_id,
                source_path=asset.source_path,
                source_sha256=asset.sha256,
                video_stream_id=asset.video_stream_id,
                audio_streams=asset.audio_streams,
                source_in_frames=clip.source_in_frames,
                source_out_frames=clip.source_out_frames,
                source_fps_num=clip.source_fps_num,
                source_fps_den=clip.source_fps_den,
                record_in_frames=clip.record_in_frames,
                record_out_frames=clip.record_out_frames,
                color_look=clip.color_look,
            )
        )

    if blockers:
        return RenderPreflightReport(ready=False, blockers=tuple(blockers))

    plan = RenderPlan(
        profile_id=profile.profile_id,
        preset_id=preset.preset_id,
        target=render_target_from_profile(profile),
        sequence_fps_num=timeline.sequence.fps_num,
        sequence_fps_den=timeline.sequence.fps_den,
        total_frames=main_video_clips[-1].record_out_frames,
        inputs=tuple(inputs),
        transitions=tuple(render_transitions),
        target_lufs=target_lufs,
    )
    return RenderPreflightReport(ready=True, plan=plan)
