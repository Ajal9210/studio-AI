"""Version 3 multi-track timeline contract.

Pure immutable data models only. This module never opens or writes media files.
"""
from __future__ import annotations

from fractions import Fraction
from itertools import pairwise
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
TrackMediaType = Literal["VIDEO", "AUDIO"]
VideoRole = Literal["MAIN_VIDEO", "BROLL", "OVERLAY", "TITLE"]
AudioRole = Literal["ORIGINAL_AUDIO", "VOICEOVER", "MUSIC", "SFX"]
TransitionEffect = Literal[
    "dissolve",
    "whip_pan",
    "zoom_blur",
    "glitch",
    "film_burn",
    "fade_from_black",
    "fade_to_black",
]


class _FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TimelineSequence(_FrozenModel):
    """Sequence-level technical settings. All rates are rational."""

    fps_num: PositiveInt = 25
    fps_den: PositiveInt = 1
    width: PositiveInt = 1920
    height: PositiveInt = 1080
    audio_sample_rate: PositiveInt = 48000


class TimelineTrack(_FrozenModel):
    """A typed timeline lane. Index is one-based within its media type."""

    track_id: str = Field(min_length=1)
    media_type: TrackMediaType
    role: VideoRole | AudioRole
    index: PositiveInt
    name: str = Field(min_length=1)
    enabled: bool = True
    muted: bool = False
    locked: bool = False
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0, allow_inf_nan=False)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_role(self) -> TimelineTrack:
        video_roles = {"MAIN_VIDEO", "BROLL", "OVERLAY", "TITLE"}
        audio_roles = {"ORIGINAL_AUDIO", "VOICEOVER", "MUSIC", "SFX"}
        if self.media_type == "VIDEO" and self.role not in video_roles:
            raise ValueError("VIDEO track must use a video role")
        if self.media_type == "AUDIO" and self.role not in audio_roles:
            raise ValueError("AUDIO track must use an audio role")
        if self.media_type == "VIDEO" and (self.muted or self.gain_db != 0.0 or self.pan != 0.0):
            raise ValueError("Audio-only track controls cannot be set on a VIDEO track")
        return self


class ColorLook(_FrozenModel):
    """Bounded, declarative color settings. No arbitrary script or file path."""

    look_id: str = Field(min_length=1)
    schema_version: PositiveInt = 1
    enabled: bool = True
    exposure: float = Field(default=0.0, ge=-5.0, le=5.0, allow_inf_nan=False)
    contrast: float = Field(default=0.0, ge=-1.0, le=1.0, allow_inf_nan=False)
    saturation: float = Field(default=1.0, ge=0.0, le=2.0, allow_inf_nan=False)
    temperature: float = Field(default=0.0, ge=-100.0, le=100.0, allow_inf_nan=False)
    tint: float = Field(default=0.0, ge=-100.0, le=100.0, allow_inf_nan=False)
    intensity: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)
    lut_asset_id: str | None = None


class VideoClip(_FrozenModel):
    """Video clip source time is measured in native source frames."""

    media_type: Literal["VIDEO"] = "VIDEO"
    clip_id: str = Field(min_length=1)
    track_id: str = Field(min_length=1)
    media_id: str = Field(min_length=1)
    source_in_frames: NonNegativeInt
    source_out_frames: PositiveInt
    source_duration_frames: PositiveInt
    source_fps_num: PositiveInt
    source_fps_den: PositiveInt = 1
    record_in_frames: NonNegativeInt
    record_out_frames: PositiveInt
    speed: float = Field(default=1.0, gt=0.0, allow_inf_nan=False)
    enabled: bool = True
    opacity: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)
    color_look: ColorLook | None = None

    @model_validator(mode="after")
    def validate_geometry(self) -> VideoClip:
        if self.source_out_frames <= self.source_in_frames:
            raise ValueError("Video source out must be greater than source in")
        if self.source_out_frames > self.source_duration_frames:
            raise ValueError("Video source range exceeds source duration")
        if self.record_out_frames <= self.record_in_frames:
            raise ValueError("Video record out must be greater than record in")
        if self.speed != 1.0:
            raise ValueError("Timeline V3 currently supports speed=1.0 only")
        return self

    @property
    def record_duration_frames(self) -> int:
        return self.record_out_frames - self.record_in_frames


class AudioClip(_FrozenModel):
    """Audio source time is measured in samples, not video frames."""

    media_type: Literal["AUDIO"] = "AUDIO"
    clip_id: str = Field(min_length=1)
    track_id: str = Field(min_length=1)
    media_id: str = Field(min_length=1)
    source_stream_id: str = Field(min_length=1)
    audio_role: AudioRole
    source_in_samples: NonNegativeInt
    source_out_samples: PositiveInt
    source_duration_samples: PositiveInt
    source_sample_rate: PositiveInt
    record_in_frames: NonNegativeInt
    record_out_frames: PositiveInt
    gain_db: float = Field(default=0.0, ge=-96.0, le=24.0, allow_inf_nan=False)
    pan: float = Field(default=0.0, ge=-1.0, le=1.0, allow_inf_nan=False)
    muted: bool = False
    fade_in_frames: NonNegativeInt = 0
    fade_out_frames: NonNegativeInt = 0
    linked_clip_id: str | None = None

    @model_validator(mode="after")
    def validate_geometry(self) -> AudioClip:
        if self.source_out_samples <= self.source_in_samples:
            raise ValueError("Audio source out must be greater than source in")
        if self.source_out_samples > self.source_duration_samples:
            raise ValueError("Audio source range exceeds source duration")
        if self.record_out_frames <= self.record_in_frames:
            raise ValueError("Audio record out must be greater than record in")
        if self.fade_in_frames + self.fade_out_frames > self.record_duration_frames:
            raise ValueError("Audio fades exceed clip record duration")
        if self.audio_role == "ORIGINAL_AUDIO" and self.linked_clip_id is None:
            raise ValueError("ORIGINAL_AUDIO must link to its video clip")
        if self.audio_role != "ORIGINAL_AUDIO" and self.linked_clip_id is not None:
            raise ValueError("Only ORIGINAL_AUDIO may use linked_clip_id")
        return self

    @property
    def record_duration_frames(self) -> int:
        return self.record_out_frames - self.record_in_frames


class TimelineTransition(_FrozenModel):
    """An explicit overlap between two adjacent MAIN_VIDEO clips."""

    transition_id: str = Field(min_length=1)
    from_clip_id: str = Field(min_length=1)
    to_clip_id: str = Field(min_length=1)
    kind: TransitionEffect
    duration_frames: PositiveInt
    alignment: Literal["center", "start", "end"] = "center"


TimelineClip = VideoClip | AudioClip


class TimelineV3(_FrozenModel):
    """Canonical multi-track timeline contract, schema version 3."""

    schema_version: Literal[3] = 3
    sequence: TimelineSequence = Field(default_factory=TimelineSequence)
    tracks: tuple[TimelineTrack, ...]
    clips: tuple[TimelineClip, ...]
    transitions: tuple[TimelineTransition, ...] = ()

    @model_validator(mode="after")
    def validate_timeline(self) -> TimelineV3:
        track_ids = [track.track_id for track in self.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError("Duplicate track_id")
        track_slots = [(track.media_type, track.index) for track in self.tracks]
        if len(track_slots) != len(set(track_slots)):
            raise ValueError("Duplicate track media_type/index")

        clip_ids = [clip.clip_id for clip in self.clips]
        if len(clip_ids) != len(set(clip_ids)):
            raise ValueError("Duplicate clip_id")
        tracks_by_id = {track.track_id: track for track in self.tracks}
        clips_by_id = {clip.clip_id: clip for clip in self.clips}

        sequence_fps = Fraction(self.sequence.fps_num, self.sequence.fps_den)
        for clip in self.clips:
            if isinstance(clip, VideoClip):
                source_fps = Fraction(clip.source_fps_num, clip.source_fps_den)
                expected_frames = Fraction(
                    clip.source_out_frames - clip.source_in_frames
                ) * sequence_fps / source_fps
                if abs(Fraction(clip.record_duration_frames) - expected_frames) >= 1:
                    raise ValueError(f"Video clip {clip.clip_id} source/record duration mismatch")
            else:
                expected_frames = Fraction(
                    clip.source_out_samples - clip.source_in_samples
                ) * sequence_fps / clip.source_sample_rate
                if abs(Fraction(clip.record_duration_frames) - expected_frames) >= 1:
                    raise ValueError(f"Audio clip {clip.clip_id} source/record duration mismatch")
            track = tracks_by_id.get(clip.track_id)
            if track is None:
                raise ValueError(f"Unknown track_id: {clip.track_id}")
            if track.media_type != clip.media_type:
                raise ValueError(f"Clip {clip.clip_id} media_type does not match its track")
            if isinstance(clip, AudioClip) and track.role != clip.audio_role:
                raise ValueError(f"Audio clip {clip.clip_id} role does not match its track")

        transition_ids = [item.transition_id for item in self.transitions]
        if len(transition_ids) != len(set(transition_ids)):
            raise ValueError("Duplicate transition_id")
        transition_pairs: set[tuple[str, str]] = set()
        for transition in self.transitions:
            pair = (transition.from_clip_id, transition.to_clip_id)
            if pair in transition_pairs:
                raise ValueError("Duplicate transition for the same clip pair")
            transition_pairs.add(pair)
            first = clips_by_id.get(transition.from_clip_id)
            second = clips_by_id.get(transition.to_clip_id)
            if not isinstance(first, VideoClip) or not isinstance(second, VideoClip):
                raise ValueError("Transitions must reference two video clips")
            first_track = tracks_by_id[first.track_id]
            second_track = tracks_by_id[second.track_id]
            if first_track.role != "MAIN_VIDEO" or second_track.track_id != first_track.track_id:
                raise ValueError("Transitions are only supported on one MAIN_VIDEO track")
            overlap = first.record_out_frames - second.record_in_frames
            if overlap <= 0 or overlap != transition.duration_frames:
                raise ValueError("Transition duration must equal the positive clip overlap")

        for clip in self.clips:
            if isinstance(clip, AudioClip) and clip.linked_clip_id is not None:
                linked = clips_by_id.get(clip.linked_clip_id)
                if not isinstance(linked, VideoClip):
                    raise ValueError("linked_clip_id must reference an existing video clip")
                if (
                    clip.record_in_frames != linked.record_in_frames
                    or clip.record_out_frames != linked.record_out_frames
                ):
                    raise ValueError("Original audio must align with its linked video clip")
                linked_track = tracks_by_id[linked.track_id]
                if linked_track.role != "MAIN_VIDEO":
                    raise ValueError("Original audio must link to a MAIN_VIDEO clip")

        main_tracks = [track for track in self.tracks if track.role == "MAIN_VIDEO"]
        if len(main_tracks) > 1:
            raise ValueError("Timeline V3 supports exactly one MAIN_VIDEO track")
        if main_tracks:
            main_track_id = main_tracks[0].track_id
            main_clips = sorted(
                (
                    clip for clip in self.clips
                    if isinstance(clip, VideoClip) and clip.track_id == main_track_id
                ),
                key=lambda clip: (clip.record_in_frames, clip.record_out_frames),
            )
            if main_clips and main_clips[0].record_in_frames != 0:
                raise ValueError("MAIN_VIDEO must start at sequence frame zero")
            adjacent_pairs: set[tuple[str, str]] = set()
            for previous, current in pairwise(main_clips):
                adjacent_pairs.add((previous.clip_id, current.clip_id))
                if current.record_in_frames > previous.record_out_frames:
                    raise ValueError("Gap in MAIN_VIDEO track")
                overlap = previous.record_out_frames - current.record_in_frames
                pair = (previous.clip_id, current.clip_id)
                if overlap > 0 and pair not in transition_pairs:
                    raise ValueError("MAIN_VIDEO overlap requires an explicit transition")
                if overlap == 0 and pair in transition_pairs:
                    raise ValueError("Transition requires an overlapping clip pair")
            if not transition_pairs.issubset(adjacent_pairs):
                raise ValueError("Transition must connect adjacent MAIN_VIDEO clips")

        return self

    @property
    def total_frames(self) -> int:
        if not self.clips:
            return 0
        return max(clip.record_out_frames for clip in self.clips)



