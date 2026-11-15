"""Immutable, versioned multi-track timeline domain models."""
from __future__ import annotations

from enum import StrEnum
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

NonEmpty = Annotated[str, Field(min_length=1)]
PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]


class TrackKind(StrEnum):
    VIDEO = "video"
    VIDEO_OVERLAY = "video_overlay"
    AUDIO_SOURCE = "audio_source"
    AUDIO_DIALOGUE = "audio_dialogue"
    AUDIO_MUSIC = "audio_music"
    AUDIO_SFX = "audio_sfx"
    SUBTITLE = "subtitle"
    GRAPHICS = "graphics"


class ClipKind(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    SUBTITLE = "subtitle"
    GRAPHIC = "graphic"


class TransitionKind(StrEnum):
    CUT = "cut"
    DISSOLVE = "dissolve"
    FADE_FROM_BLACK = "fade_from_black"
    FADE_TO_BLACK = "fade_to_black"
    WHIP_PAN = "whip_pan"
    ZOOM_BLUR = "zoom_blur"
    GLITCH = "glitch"
    FILM_BURN = "film_burn"


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RationalRate(_FrozenModel):
    numerator: PositiveInt = 1
    denominator: PositiveInt = 1


class SequenceSettings(_FrozenModel):
    width: PositiveInt = 1920
    height: PositiveInt = 1080
    fps_num: PositiveInt = 25
    fps_den: PositiveInt = 1
    audio_sample_rate: PositiveInt = 48000
    pixel_aspect_num: PositiveInt = 1
    pixel_aspect_den: PositiveInt = 1
    color_space: NonEmpty = "rec709"
    duration_frames: NonNegativeInt | None = None


class AudioStream(_FrozenModel):
    stream_id: NonEmpty
    sample_rate: PositiveInt
    channels: PositiveInt
    duration_samples: PositiveInt | None = None
    codec: str | None = None


class MediaAsset(_FrozenModel):
    media_id: NonEmpty
    media_type: Literal["video", "audio", "image"] = "video"
    media_ref: NonEmpty
    sha256: str | None = None
    duration_frames: NonNegativeInt | None = None
    fps_num: PositiveInt | None = None
    fps_den: PositiveInt | None = None
    audio_streams: tuple[AudioStream, ...] = ()

    @model_validator(mode="after")
    def validate_timebase(self) -> MediaAsset:
        if (self.fps_num is None) != (self.fps_den is None):
            raise ValueError("fps_num and fps_den must be supplied together")
        if self.media_type == "video" and self.fps_num is None:
            raise ValueError("video media requires source FPS")
        ids = [stream.stream_id for stream in self.audio_streams]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate audio stream_id")
        return self


class TimelineTrack(_FrozenModel):
    track_id: NonEmpty
    name: NonEmpty
    kind: TrackKind
    order: NonNegativeInt
    enabled: bool = True
    muted: bool = False
    solo: bool = False
    locked: bool = False


class Transform(_FrozenModel):
    position_x: float = 0.0
    position_y: float = 0.0
    scale_x: float = Field(default=1.0, gt=0.0)
    scale_y: float = Field(default=1.0, gt=0.0)
    rotation_degrees: float = 0.0
    anchor_x: float = 0.5
    anchor_y: float = 0.5
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def finite_values(self) -> Transform:
        values = (
            self.position_x, self.position_y, self.scale_x, self.scale_y,
            self.rotation_degrees, self.anchor_x, self.anchor_y, self.opacity,
        )
        if not all(isfinite(value) for value in values):
            raise ValueError("transform values must be finite")
        return self


class AudioPlacement(_FrozenModel):
    stream_id: NonEmpty | None = None
    sample_rate: PositiveInt
    sample_start: NonNegativeInt
    sample_end: PositiveInt
    gain_db: float = 0.0
    pan: float = Field(default=0.0, ge=-1.0, le=1.0)
    fade_in_frames: NonNegativeInt = 0
    fade_out_frames: NonNegativeInt = 0
    source_audio_policy: Literal["retain", "mute", "detached", "replace"] = "retain"

    @model_validator(mode="after")
    def valid_samples(self) -> AudioPlacement:
        if self.sample_end <= self.sample_start:
            raise ValueError("sample_end must be greater than sample_start")
        if not isfinite(self.gain_db):
            raise ValueError("gain_db must be finite")
        return self


class ParameterValue(_FrozenModel):
    key: NonEmpty
    value: str | int | float | bool | None

    @model_validator(mode="after")
    def finite_number(self) -> ParameterValue:
        if isinstance(self.value, float) and not isfinite(self.value):
            raise ValueError("parameter numeric values must be finite")
        return self


class EffectIntent(_FrozenModel):
    effect_id: NonEmpty
    version: NonEmpty
    parameters: tuple[ParameterValue, ...] = ()
    support: Literal["native", "approximated", "unsupported", "unresolved"] = "unresolved"


class ColorIntent(_FrozenModel):
    look_id: NonEmpty
    version: NonEmpty
    resolved_parameters: tuple[ParameterValue, ...] | None = None
    support: Literal["native", "approximated", "unsupported", "unresolved"] = "unresolved"


class SubtitlePayload(_FrozenModel):
    text: str
    language: NonEmpty
    template_id: NonEmpty
    template_version: NonEmpty
    speaker: str | None = None


class TimelineClip(_FrozenModel):
    clip_id: NonEmpty
    track_id: NonEmpty
    kind: ClipKind
    timeline_start_frame: NonNegativeInt
    timeline_end_frame: PositiveInt
    media_id: NonEmpty | None = None
    source_in_frame: NonNegativeInt | None = None
    source_out_frame: PositiveInt | None = None
    source_fps_num: PositiveInt | None = None
    source_fps_den: PositiveInt | None = None
    playback_rate: RationalRate = Field(default_factory=RationalRate)
    enabled: bool = True
    transform: Transform | None = None
    audio: AudioPlacement | None = None
    subtitle: SubtitlePayload | None = None
    generator_payload: tuple[ParameterValue, ...] | None = None
    effects: tuple[EffectIntent, ...] = ()
    color: ColorIntent | None = None
    origin_decision_id: str | None = None
    human_override_reason: str | None = None

    @model_validator(mode="after")
    def validate_clip(self) -> TimelineClip:
        if self.timeline_end_frame <= self.timeline_start_frame:
            raise ValueError("timeline_end_frame must be greater than start")
        video_source_fields = (
            self.source_in_frame, self.source_out_frame,
            self.source_fps_num, self.source_fps_den,
        )
        if self.kind == ClipKind.VIDEO:
            if self.media_id is None:
                raise ValueError("video clips require media_id")
            if any(value is None for value in video_source_fields):
                raise ValueError("video clips require source frame range and FPS")
            assert self.source_in_frame is not None and self.source_out_frame is not None
            if self.source_out_frame <= self.source_in_frame:
                raise ValueError("source_out_frame must be greater than source_in_frame")
            if self.audio is not None and (
                self.audio.fade_in_frames + self.audio.fade_out_frames
                > self.timeline_end_frame - self.timeline_start_frame
            ):
                raise ValueError("original audio fades exceed clip record duration")
        elif self.kind == ClipKind.AUDIO:
            if self.media_id is None:
                raise ValueError("audio clips require media_id")
            if self.audio is None:
                # Preserve readability of legacy schema-v1 frame-based audio clips.
                if any(value is None for value in video_source_fields):
                    raise ValueError(
                        "legacy audio clips require complete source frame range and FPS"
                    )
                assert self.source_in_frame is not None and self.source_out_frame is not None
                if self.source_out_frame <= self.source_in_frame:
                    raise ValueError("source_out_frame must be greater than source_in_frame")
            else:
                if any(value is not None for value in video_source_fields):
                    raise ValueError("audio clips use sample timing, not video source frames")
                if (
                    self.audio.fade_in_frames + self.audio.fade_out_frames
                    > self.timeline_end_frame - self.timeline_start_frame
                ):
                    raise ValueError("audio fades exceed clip record duration")
        else:
            if self.media_id is not None or any(
                value is not None for value in video_source_fields
            ):
                raise ValueError("subtitle/graphic clips cannot define source media timing")
            if self.audio is not None:
                raise ValueError("subtitle/graphic clips cannot define audio placement")
        if self.kind == ClipKind.SUBTITLE and self.subtitle is None:
            raise ValueError("subtitle clips require subtitle payload")
        if self.kind == ClipKind.GRAPHIC and self.generator_payload is None:
            raise ValueError("graphic clips require generator_payload")
        if self.kind != ClipKind.SUBTITLE and self.subtitle is not None:
            raise ValueError("only subtitle clips may define subtitle payload")
        if self.kind != ClipKind.GRAPHIC and self.generator_payload is not None:
            raise ValueError("only graphic clips may define generator_payload")
        return self


class TimelineTransition(_FrozenModel):
    transition_id: NonEmpty
    from_clip_id: NonEmpty
    to_clip_id: NonEmpty
    kind: TransitionKind
    duration_frames: NonNegativeInt
    outgoing_handle_frames: NonNegativeInt = 0
    incoming_handle_frames: NonNegativeInt = 0
    parameters: tuple[ParameterValue, ...] = ()

    @model_validator(mode="after")
    def valid_duration(self) -> TimelineTransition:
        if self.kind == TransitionKind.CUT and self.duration_frames != 0:
            raise ValueError("cut transition duration must be zero")
        if self.kind != TransitionKind.CUT and self.duration_frames == 0:
            raise ValueError("non-cut transition duration must be positive")
        if self.outgoing_handle_frames < self.duration_frames:
            raise ValueError("transition requires sufficient outgoing source handles")
        if self.incoming_handle_frames < self.duration_frames:
            raise ValueError("transition requires sufficient incoming source handles")
        return self


class TimelineProject(_FrozenModel):
    schema_id: Literal["ai-editor-timeline/1"] = "ai-editor-timeline/1"
    project_id: NonEmpty
    name: NonEmpty
    sequence: SequenceSettings
    tracks: tuple[TimelineTrack, ...]
    media: tuple[MediaAsset, ...] = ()
    clips: tuple[TimelineClip, ...] = ()
    transitions: tuple[TimelineTransition, ...] = ()
    creative_profile_id: str | None = None

    @model_validator(mode="after")
    def validate_references(self) -> TimelineProject:
        track_ids = [track.track_id for track in self.tracks]
        media_ids = [asset.media_id for asset in self.media]
        clip_ids = [clip.clip_id for clip in self.clips]
        transition_ids = [item.transition_id for item in self.transitions]
        for label, values in (
            ("track_id", track_ids), ("media_id", media_ids),
            ("clip_id", clip_ids), ("transition_id", transition_ids),
        ):
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {label}")
        track_map = {track.track_id: track for track in self.tracks}
        media_map = {asset.media_id: asset for asset in self.media}
        clip_map = {clip.clip_id: clip for clip in self.clips}
        compatible = {
            TrackKind.VIDEO: {ClipKind.VIDEO},
            TrackKind.VIDEO_OVERLAY: {ClipKind.VIDEO},
            TrackKind.AUDIO_SOURCE: {ClipKind.AUDIO},
            TrackKind.AUDIO_DIALOGUE: {ClipKind.AUDIO},
            TrackKind.AUDIO_MUSIC: {ClipKind.AUDIO},
            TrackKind.AUDIO_SFX: {ClipKind.AUDIO},
            TrackKind.SUBTITLE: {ClipKind.SUBTITLE},
            TrackKind.GRAPHICS: {ClipKind.GRAPHIC},
        }
        for clip in self.clips:
            track = track_map.get(clip.track_id)
            if track is None:
                raise ValueError(f"clip {clip.clip_id}: track not found")
            if clip.kind not in compatible[track.kind]:
                raise ValueError(f"clip {clip.clip_id}: clip kind incompatible with track")
            if clip.media_id is not None:
                asset = media_map.get(clip.media_id)
                if asset is None:
                    raise ValueError(f"clip {clip.clip_id}: media not found")
                expected_media_type = "video" if clip.kind == ClipKind.VIDEO else "audio"
                if asset.media_type != expected_media_type:
                    raise ValueError(
                        f"clip {clip.clip_id}: {clip.kind.value} clip requires "
                        f"{expected_media_type} media"
                    )
                if (
                    asset.duration_frames is not None
                    and clip.source_out_frame is not None
                    and clip.source_out_frame > asset.duration_frames
                ):
                    raise ValueError(
                        f"clip {clip.clip_id}: source range exceeds media duration"
                    )
                if asset.fps_num is not None and (
                    clip.source_fps_num != asset.fps_num or clip.source_fps_den != asset.fps_den
                ):
                    raise ValueError(f"clip {clip.clip_id}: source FPS differs from media metadata")
                if clip.audio is not None:
                    matching_streams = {
                        stream.stream_id: stream for stream in asset.audio_streams
                    }
                    if clip.audio.stream_id is not None:
                        stream = matching_streams.get(clip.audio.stream_id)
                        if stream is None:
                            raise ValueError(f"clip {clip.clip_id}: audio stream not found")
                        if stream.sample_rate != clip.audio.sample_rate:
                            raise ValueError(
                                f"clip {clip.clip_id}: audio sample rate differs from stream"
                            )
                        if (
                            stream.duration_samples is not None
                            and clip.audio.sample_end > stream.duration_samples
                        ):
                            raise ValueError(
                                f"clip {clip.clip_id}: audio source range exceeds stream duration"
                            )
                    elif clip.kind == ClipKind.AUDIO and len(matching_streams) != 1:
                        raise ValueError(
                            f"clip {clip.clip_id}: audio clip must identify its stream "
                            "when media has zero or multiple audio streams"
                        )
        for transition in self.transitions:
            left = clip_map.get(transition.from_clip_id)
            right = clip_map.get(transition.to_clip_id)
            if left is None or right is None:
                raise ValueError(f"transition {transition.transition_id}: clip reference not found")
            if left.track_id != right.track_id:
                raise ValueError("transition clips must share a track")
            if left.timeline_end_frame != right.timeline_start_frame:
                raise ValueError("transition clips must be adjacent")
            if transition.duration_frames > left.timeline_end_frame - left.timeline_start_frame:
                raise ValueError("transition exceeds left clip duration")
            if transition.duration_frames > right.timeline_end_frame - right.timeline_start_frame:
                raise ValueError("transition exceeds right clip duration")
            if transition.duration_frames > 0:
                if left.media_id is None or right.media_id is None:
                    raise ValueError("transitions require source-backed clips in v1")
                left_asset = media_map[left.media_id]
                if (
                    left_asset.duration_frames is not None
                    and left.source_out_frame is not None
                    and left.source_out_frame + transition.outgoing_handle_frames
                    > left_asset.duration_frames
                ):
                    raise ValueError("outgoing transition handles exceed source media")
                if (
                    right.source_in_frame is None
                    or right.source_in_frame < transition.incoming_handle_frames
                ):
                    raise ValueError("incoming transition handles exceed source media")
        if self.sequence.duration_frames is not None and any(
            clip.timeline_end_frame > self.sequence.duration_frames for clip in self.clips
        ):
            raise ValueError("clip exceeds sequence duration")
        return self


__all__ = [
    "AudioPlacement", "AudioStream", "ClipKind", "ColorIntent", "EffectIntent",
    "MediaAsset", "ParameterValue", "RationalRate", "SequenceSettings", "SubtitlePayload",
    "TimelineClip", "TimelineProject", "TimelineTrack", "TimelineTransition",
    "TrackKind", "Transform", "TransitionKind",
]
