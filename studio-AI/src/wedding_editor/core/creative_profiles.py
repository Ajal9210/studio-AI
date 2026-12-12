"""Universal creative profiles for AI Editor projects."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .config import PROJECT_ROOT
from .models import TransitionKind
from .timeline_v3 import AudioRole, ColorLook, TimelineSequence, TimelineTrack, VideoRole

ProjectType = Literal[
    "wedding",
    "event",
    "commercial",
    "product",
    "social",
    "automotive",
    "motion",
    "custom",
]
AspectRatio = Literal["16:9", "9:16", "1:1", "4:5", "custom"]
CutMode = Literal["beat", "downbeat", "speech_pause", "manual"]
AnalysisModule = Literal["scene_detection", "quality_scoring", "camera_sync"]
TimelineTrackRole = VideoRole | AudioRole


class QualityWeights(BaseModel):
    """Normalized weights for the implemented visual quality metrics."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sharpness: float = Field(default=0.50, ge=0.0, le=1.0)
    exposure: float = Field(default=0.30, ge=0.0, le=1.0)
    contrast: float = Field(default=0.20, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_weight_sum(self) -> Self:
        if abs(self.sharpness + self.exposure + self.contrast - 1.0) > 1e-6:
            raise ValueError("Quality metric weights must sum to 1.0.")
        return self


class QualityThresholds(BaseModel):
    """Profile-specific floors and selection ratio for current visual metrics."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min_total_score: float = Field(default=0.0, ge=0.0, le=1.0)
    min_sharpness: float = Field(default=0.0, ge=0.0, le=1.0)
    min_exposure: float = Field(default=0.0, ge=0.0, le=1.0)
    min_contrast: float = Field(default=0.0, ge=0.0, le=1.0)
    selection_ratio: float = Field(default=0.70, gt=0.0, le=1.0)
    weights: QualityWeights = Field(default_factory=QualityWeights)


class CreativeProfileError(ValueError):
    """Raised when a creative profile catalogue is missing or invalid."""


class CreativeProfile(BaseModel):
    """Validated creative intent and delivery defaults for one project type."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str = Field(min_length=2, max_length=48, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=2, max_length=80)
    project_type: ProjectType
    description: str = Field(min_length=5, max_length=300)
    aspect_ratio: AspectRatio = "16:9"
    width: int = Field(gt=0, le=7680)
    height: int = Field(gt=0, le=7680)
    fps_num: int = Field(default=25, gt=0, le=120000)
    fps_den: int = Field(default=1, gt=0, le=1001)
    shot_min_seconds: float = Field(gt=0, le=120)
    shot_max_seconds: float = Field(gt=0, le=300)
    cut_on: CutMode = "manual"
    transition: TransitionKind = "cut"
    transition_frames: int = Field(default=0, ge=0, le=250)
    music_sync: bool = True
    analysis_modules: tuple[AnalysisModule, ...] = (
        "scene_detection",
        "quality_scoring",
    )
    quality_thresholds: QualityThresholds = Field(default_factory=QualityThresholds)
    timeline_tracks: tuple[TimelineTrackRole, ...] = (
        "MAIN_VIDEO",
        "BROLL",
        "ORIGINAL_AUDIO",
        "VOICEOVER",
        "MUSIC",
        "SFX",
    )
    color_look: str = Field(default="neutral", min_length=2, max_length=40)

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        if self.shot_max_seconds <= self.shot_min_seconds:
            raise ValueError("shot_max_seconds must be greater than shot_min_seconds")
        if not {"scene_detection", "quality_scoring"}.issubset(self.analysis_modules):
            raise ValueError(
                "Every creative profile must enable scene_detection and quality_scoring."
            )
        if len(self.analysis_modules) != len(set(self.analysis_modules)):
            raise ValueError("Analysis modules must not contain duplicates.")
        if not self.timeline_tracks or self.timeline_tracks.count("MAIN_VIDEO") != 1:
            raise ValueError("A timeline profile must define exactly one MAIN_VIDEO track.")
        if len(self.timeline_tracks) != len(set(self.timeline_tracks)):
            raise ValueError("Timeline track roles must not contain duplicates.")
        if "camera_sync" in self.analysis_modules and "ORIGINAL_AUDIO" not in self.timeline_tracks:
            raise ValueError("camera_sync requires an ORIGINAL_AUDIO timeline track.")
        if self.music_sync and "MUSIC" not in self.timeline_tracks:
            raise ValueError("music_sync requires a MUSIC timeline track.")
        if self.cut_on in {"beat", "downbeat"} and not self.music_sync:
            raise ValueError("Beat-based cutting requires music_sync.")
        if self.cut_on == "speech_pause" and not {
            "ORIGINAL_AUDIO",
            "VOICEOVER",
        }.intersection(self.timeline_tracks):
            raise ValueError("Speech-pause cutting requires an audio timeline track.")
        if self.transition == "cut" and self.transition_frames != 0:
            raise ValueError("A cut transition must have zero duration.")
        if self.transition != "cut" and self.transition_frames == 0:
            raise ValueError("A non-cut transition must have a positive duration.")
        if self.aspect_ratio != "custom":
            expected = {
                "16:9": 16 / 9,
                "9:16": 9 / 16,
                "1:1": 1.0,
                "4:5": 4 / 5,
            }[self.aspect_ratio]
            if abs(self.width / self.height - expected) > 0.025:
                raise ValueError("width and height do not match the selected aspect ratio.")
        return self


class CreativeProfileCatalog(BaseModel):
    """A versioned, validated catalogue of supported creative workflows."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1] = 1
    default_profile: str
    profiles: dict[str, CreativeProfile]

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        if not self.profiles:
            raise ValueError("At least one creative profile is required.")
        for key, profile in self.profiles.items():
            if key != profile.profile_id:
                raise ValueError(f"Profile key '{key}' does not match its profile_id.")
        if self.default_profile not in self.profiles:
            raise ValueError("default_profile does not exist in profiles.")
        required_types = {
            "wedding",
            "event",
            "commercial",
            "product",
            "social",
            "automotive",
            "motion",
            "custom",
        }
        available_types = {profile.project_type for profile in self.profiles.values()}
        missing = required_types - available_types
        if missing:
            raise ValueError(
                f"Creative profile catalogue is missing project types: {sorted(missing)}"
            )
        return self

    def get(self, profile_id: str) -> CreativeProfile:
        try:
            return self.profiles[profile_id]
        except KeyError as exc:
            raise CreativeProfileError(f"Unknown creative profile: {profile_id}") from exc

    def default_for(self, project_type: ProjectType | str) -> CreativeProfile:
        matches = [
            profile for profile in self.profiles.values() if profile.project_type == project_type
        ]
        if not matches:
            raise CreativeProfileError(f"No profile is configured for project type: {project_type}")
        preferred = self.profiles[self.default_profile]
        return preferred if preferred.project_type == project_type else matches[0]


def load_profile_catalog(path: Path | None = None) -> CreativeProfileCatalog:
    """Load and validate the shipped profile catalogue without touching media."""
    source = path or PROJECT_ROOT / "configs" / "creative_profiles.yaml"
    try:
        raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CreativeProfileError(f"Could not read creative profile catalogue: {source}") from exc
    try:
        return CreativeProfileCatalog.model_validate(raw)
    except Exception as exc:
        raise CreativeProfileError("Creative profile catalogue failed validation.") from exc


class CreativeTimelineTemplate(BaseModel):
    """Resolved V3 timeline defaults for a selected creative profile."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str
    sequence: TimelineSequence
    tracks: tuple[TimelineTrack, ...]
    cut_on: CutMode
    transition: TransitionKind
    transition_frames: int
    music_sync: bool
    analysis_modules: tuple[AnalysisModule, ...]
    quality_thresholds: QualityThresholds
    default_color_look: ColorLook


_VIDEO_TRACK_ROLES = frozenset({"MAIN_VIDEO", "BROLL", "OVERLAY", "TITLE"})
_TRACK_NAMES = {
    "MAIN_VIDEO": "Main Video",
    "BROLL": "B-Roll",
    "OVERLAY": "Overlay",
    "TITLE": "Titles",
    "ORIGINAL_AUDIO": "Original Audio",
    "VOICEOVER": "Voiceover",
    "MUSIC": "Music",
    "SFX": "Sound Effects",
}
_COLOR_LOOK_PRESETS: dict[str, dict[str, float]] = {
    "warm_cinematic": {
        "exposure": 0.1,
        "contrast": 0.08,
        "saturation": 1.05,
        "temperature": 8.0,
        "intensity": 0.7,
    },
    "natural": {},
    "brand_clean": {
        "contrast": 0.08,
        "saturation": 1.02,
        "intensity": 0.8,
    },
    "studio_clean": {
        "contrast": 0.04,
        "saturation": 0.96,
        "intensity": 0.75,
    },
    "motion_vibrant": {
        "exposure": 0.06,
        "contrast": 0.14,
        "saturation": 1.18,
        "intensity": 0.85,
    },
    "vivid_social": {
        "exposure": 0.08,
        "contrast": 0.12,
        "saturation": 1.15,
        "intensity": 0.85,
    },
    "contrast_automotive": {
        "contrast": 0.18,
        "saturation": 1.04,
        "temperature": -2.0,
        "intensity": 0.85,
    },
    "neutral": {},
}


def build_timeline_template(profile: CreativeProfile) -> CreativeTimelineTemplate:
    """Resolve a creative profile into a concrete V3 sequence and track layout.

    This creates metadata only. It does not create clips, inspect media, or
    apply the default look to source footage.
    """
    sequence = TimelineSequence(
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
        width=profile.width,
        height=profile.height,
    )
    video_index = 1
    audio_index = 1
    tracks: list[TimelineTrack] = []
    for role in profile.timeline_tracks:
        if role in _VIDEO_TRACK_ROLES:
            track = TimelineTrack(
                track_id=f"{profile.profile_id}-{role.lower()}",
                media_type="VIDEO",
                role=role,
                index=video_index,
                name=_TRACK_NAMES[role],
            )
            video_index += 1
        else:
            track = TimelineTrack(
                track_id=f"{profile.profile_id}-{role.lower()}",
                media_type="AUDIO",
                role=role,
                index=audio_index,
                name=_TRACK_NAMES[role],
            )
            audio_index += 1
        tracks.append(track)

    look_parameters = _COLOR_LOOK_PRESETS.get(profile.color_look, {})
    default_color_look = ColorLook(
        look_id=profile.color_look,
        exposure=look_parameters.get("exposure", 0.0),
        contrast=look_parameters.get("contrast", 0.0),
        saturation=look_parameters.get("saturation", 1.0),
        temperature=look_parameters.get("temperature", 0.0),
        tint=look_parameters.get("tint", 0.0),
        intensity=look_parameters.get("intensity", 1.0),
    )
    return CreativeTimelineTemplate(
        profile_id=profile.profile_id,
        sequence=sequence,
        tracks=tuple(tracks),
        cut_on=profile.cut_on,
        transition=profile.transition,
        transition_frames=profile.transition_frames,
        music_sync=profile.music_sync,
        analysis_modules=profile.analysis_modules,
        quality_thresholds=profile.quality_thresholds,
        default_color_look=default_color_look,
    )

