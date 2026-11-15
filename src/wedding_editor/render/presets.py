"""B9 render preset policy and metadata-only output QC contracts.

This module does not invoke FFmpeg, open media, render, or modify projects.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from wedding_editor.core.creative_profiles import CreativeProfile

Container = Literal["mp4", "mov"]
VideoEncoder = Literal["libx264", "libx265", "prores_ks"]
AudioEncoder = Literal["aac", "pcm_s24le"]
AspectPolicy = Literal["fit_pad", "fill_crop"]
EncoderSpeed = Literal[
    "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"
]


class RenderPreset(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    preset_id: str = Field(min_length=3, max_length=48, pattern=r"^[a-z0-9][a-z0-9_-]+$")
    name: str = Field(min_length=3, max_length=80)
    container: Container
    video_encoder: VideoEncoder
    crf: int | None = Field(default=None, ge=0, le=51)
    encoder_speed: EncoderSpeed | None = None
    prores_profile: int | None = Field(default=None, ge=0, le=5)
    pixel_format: Literal["yuv420p", "yuv422p10le"]
    audio_encoder: AudioEncoder
    audio_bitrate_kbps: int | None = Field(default=None, ge=64, le=512)
    audio_sample_rate: Literal[48000] = 48000
    audio_channels: Literal[2] = 2
    aspect_policy: AspectPolicy = "fit_pad"
    color_primaries: Literal["bt709"] = "bt709"
    color_transfer: Literal["bt709"] = "bt709"
    color_space: Literal["bt709"] = "bt709"
    color_range: Literal["tv"] = "tv"
    faststart: bool = True

    @model_validator(mode="after")
    def validate_encoder_contract(self) -> RenderPreset:
        if self.video_encoder in {"libx264", "libx265"}:
            if self.container != "mp4":
                raise ValueError("H.264/H.265 delivery presets must use MP4.")
            if self.crf is None or self.encoder_speed is None:
                raise ValueError("H.264/H.265 presets require CRF and encoder speed.")
            if self.prores_profile is not None:
                raise ValueError("ProRes profile is not valid for H.264/H.265.")
            if self.pixel_format != "yuv420p" or self.audio_encoder != "aac":
                raise ValueError("H.264/H.265 delivery requires yuv420p video and AAC audio.")
            if self.audio_bitrate_kbps is None or not self.faststart:
                raise ValueError("MP4 delivery requires AAC bitrate and faststart.")
        else:
            if self.container != "mov":
                raise ValueError("ProRes master presets must use MOV.")
            if self.prores_profile != 3 or self.crf is not None or self.encoder_speed is not None:
                raise ValueError("ProRes 422 HQ requires profile 3 and no CRF/speed setting.")
            if self.pixel_format != "yuv422p10le" or self.audio_encoder != "pcm_s24le":
                raise ValueError("ProRes master requires 10-bit 4:2:2 video and PCM 24-bit audio.")
            if self.audio_bitrate_kbps is not None or self.faststart:
                raise ValueError("ProRes master does not use AAC bitrate or MP4 faststart.")
        return self


class RenderTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    profile_id: str
    width: int = Field(gt=0, le=7680)
    height: int = Field(gt=0, le=7680)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_chroma_dimensions(self) -> RenderTarget:
        if self.width % 2 or self.height % 2:
            raise ValueError("Current render presets require even output dimensions.")
        return self

    @property
    def fps(self) -> float:
        return self.fps_num / self.fps_den


class RenderProbe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    container: Container
    video_codec: Literal["h264", "hevc", "prores"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    frame_count: int = Field(gt=0)
    duration_seconds: float = Field(gt=0)
    pixel_format: str
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_space: str | None = None
    color_range: str | None = None
    audio_codec: str | None = None
    audio_sample_rate: int | None = None
    audio_channels: int | None = None

    @property
    def fps(self) -> float:
        return self.fps_num / self.fps_den


class RenderQCResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    passed: bool
    issues: tuple[str, ...]
    expected_frame_count: int
    actual_frame_count: int


PRESETS: tuple[RenderPreset, ...] = (
    RenderPreset(
        preset_id="h264_preview",
        name="H.264 Fast Preview",
        container="mp4",
        video_encoder="libx264",
        crf=23,
        encoder_speed="veryfast",
        pixel_format="yuv420p",
        audio_encoder="aac",
        audio_bitrate_kbps=128,
    ),
    RenderPreset(
        preset_id="h264_delivery",
        name="H.264 Delivery",
        container="mp4",
        video_encoder="libx264",
        crf=20,
        encoder_speed="medium",
        pixel_format="yuv420p",
        audio_encoder="aac",
        audio_bitrate_kbps=192,
    ),
    RenderPreset(
        preset_id="h264_high_quality",
        name="H.264 High Quality",
        container="mp4",
        video_encoder="libx264",
        crf=18,
        encoder_speed="slow",
        pixel_format="yuv420p",
        audio_encoder="aac",
        audio_bitrate_kbps=320,
    ),
    RenderPreset(
        preset_id="hevc_compact",
        name="HEVC Compact Delivery",
        container="mp4",
        video_encoder="libx265",
        crf=22,
        encoder_speed="medium",
        pixel_format="yuv420p",
        audio_encoder="aac",
        audio_bitrate_kbps=192,
    ),
    RenderPreset(
        preset_id="prores_422_hq_master",
        name="ProRes 422 HQ Master",
        container="mov",
        video_encoder="prores_ks",
        prores_profile=3,
        pixel_format="yuv422p10le",
        audio_encoder="pcm_s24le",
        faststart=False,
    ),
)


def get_render_preset(preset_id: str) -> RenderPreset:
    for preset in PRESETS:
        if preset.preset_id == preset_id:
            return preset
    raise ValueError(f"Unknown render preset: {preset_id}")


def render_target_from_profile(profile: CreativeProfile) -> RenderTarget:
    return RenderTarget(
        profile_id=profile.profile_id,
        width=profile.width,
        height=profile.height,
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
    )


def build_video_filter(target: RenderTarget, *, aspect_policy: AspectPolicy = "fit_pad") -> str:
    fps = f"{target.fps_num}/{target.fps_den}"
    if aspect_policy == "fit_pad":
        framing = (
            f"scale={target.width}:{target.height}:force_original_aspect_ratio=decrease,"
            f"pad={target.width}:{target.height}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
    else:
        framing = (
            f"scale={target.width}:{target.height}:force_original_aspect_ratio=increase,"
            f"crop={target.width}:{target.height}"
        )
    return f"{framing},setsar=1,fps={fps}"


def build_encoder_args(preset: RenderPreset) -> list[str]:
    """Build output-side arguments only. This function never executes FFmpeg."""
    args = ["-c:v", preset.video_encoder]
    if preset.video_encoder in {"libx264", "libx265"}:
        assert preset.encoder_speed is not None and preset.crf is not None
        args.extend(["-preset", preset.encoder_speed, "-crf", str(preset.crf)])
    else:
        assert preset.prores_profile is not None
        args.extend(["-profile:v", str(preset.prores_profile)])
    args.extend(
        [
            "-pix_fmt",
            preset.pixel_format,
            "-color_primaries",
            preset.color_primaries,
            "-color_trc",
            preset.color_transfer,
            "-colorspace",
            preset.color_space,
            "-color_range",
            preset.color_range,
            "-fps_mode",
            "cfr",
            "-c:a",
            preset.audio_encoder,
            "-ar",
            str(preset.audio_sample_rate),
            "-ac",
            str(preset.audio_channels),
        ]
    )
    if preset.audio_bitrate_kbps is not None:
        args.extend(["-b:a", f"{preset.audio_bitrate_kbps}k"])
    if preset.faststart:
        args.extend(["-movflags", "+faststart"])
    if preset.video_encoder == "libx265":
        args.extend(["-tag:v", "hvc1"])
    return args


def parse_ffprobe_payload(
    payload: dict[str, object],
    *,
    container: Container,
) -> RenderProbe:
    """Normalize FFprobe JSON metadata into the strict render QC schema."""
    raw_streams = payload.get("streams")
    format_data = payload.get("format")
    if not isinstance(raw_streams, list) or not isinstance(format_data, dict):
        raise ValueError("FFprobe payload is missing streams or format metadata.")
    streams = [item for item in raw_streams if isinstance(item, dict)]
    video_streams = [item for item in streams if item.get("codec_type") == "video"]
    if not video_streams:
        raise ValueError("FFprobe payload contains no video stream.")
    video = video_streams[0]
    codec_name = video.get("codec_name")
    codec_map: dict[str, Literal["h264", "hevc", "prores"]] = {
        "h264": "h264",
        "hevc": "hevc",
        "prores": "prores",
    }
    if not isinstance(codec_name, str) or codec_name not in codec_map:
        raise ValueError(f"Unsupported rendered video codec: {codec_name!r}")
    try:
        frame_rate = Fraction(str(video["avg_frame_rate"]))
        frame_count = int(video["nb_read_frames"])
        duration = float(format_data["duration"])
        width = int(video["width"])
        height = int(video["height"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise ValueError("FFprobe video timing or geometry metadata is invalid.") from exc
    if frame_rate <= 0 or frame_count <= 0 or not math.isfinite(duration) or duration <= 0:
        raise ValueError("FFprobe video timing metadata must be positive.")

    audio_streams = [item for item in streams if item.get("codec_type") == "audio"]
    audio = audio_streams[0] if audio_streams else None
    audio_sample_rate = None
    audio_channels = None
    audio_codec = None
    if audio is not None:
        try:
            audio_sample_rate = int(audio["sample_rate"])
            audio_channels = int(audio["channels"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("FFprobe audio metadata is incomplete.") from exc
        raw_audio_codec = audio.get("codec_name")
        audio_codec = raw_audio_codec if isinstance(raw_audio_codec, str) else None

    def optional_text(value: object) -> str | None:
        return value if isinstance(value, str) else None

    return RenderProbe(
        container=container,
        video_codec=codec_map[codec_name],
        width=width,
        height=height,
        fps_num=frame_rate.numerator,
        fps_den=frame_rate.denominator,
        frame_count=frame_count,
        duration_seconds=duration,
        pixel_format=str(video.get("pix_fmt", "")),
        color_primaries=optional_text(video.get("color_primaries")),
        color_transfer=optional_text(video.get("color_transfer")),
        color_space=optional_text(video.get("color_space")),
        color_range=optional_text(video.get("color_range")),
        audio_codec=audio_codec,
        audio_sample_rate=audio_sample_rate,
        audio_channels=audio_channels,
    )


def validate_render_probe(
    probe: RenderProbe,
    preset: RenderPreset,
    target: RenderTarget,
    *,
    expected_duration_seconds: float,
    audio_required: bool = True,
    duration_tolerance_seconds: float = 0.5,
) -> RenderQCResult:
    """Validate technical delivery properties without opening or rendering media."""
    if not math.isfinite(expected_duration_seconds) or expected_duration_seconds <= 0:
        raise ValueError("Expected duration must be a finite positive number.")
    if duration_tolerance_seconds < 0:
        raise ValueError("Duration tolerance cannot be negative.")
    issues: list[str] = []
    expected_codec = {"libx264": "h264", "libx265": "hevc", "prores_ks": "prores"}[
        preset.video_encoder
    ]
    checks = (
        (probe.container == preset.container, "container_mismatch"),
        (probe.video_codec == expected_codec, "video_codec_mismatch"),
        ((probe.width, probe.height) == (target.width, target.height), "resolution_mismatch"),
        (math.isclose(probe.fps, target.fps, rel_tol=0, abs_tol=1e-6), "frame_rate_mismatch"),
        (probe.pixel_format == preset.pixel_format, "pixel_format_mismatch"),
        (probe.color_primaries == preset.color_primaries, "color_primaries_mismatch"),
        (probe.color_transfer == preset.color_transfer, "color_transfer_mismatch"),
        (probe.color_space == preset.color_space, "color_space_mismatch"),
        (probe.color_range == preset.color_range, "color_range_mismatch"),
        (
            abs(probe.duration_seconds - expected_duration_seconds) <= duration_tolerance_seconds,
            "duration_mismatch",
        ),
    )
    issues.extend(code for passed, code in checks if not passed)
    expected_frames = round(expected_duration_seconds * target.fps)
    if abs(probe.frame_count - expected_frames) > 1:
        issues.append("frame_count_mismatch")
    if audio_required and probe.audio_codec is None:
        issues.append("audio_stream_missing")
    if probe.audio_codec is not None:
        if probe.audio_codec != preset.audio_encoder:
            issues.append("audio_codec_mismatch")
        if probe.audio_sample_rate != preset.audio_sample_rate:
            issues.append("audio_sample_rate_mismatch")
        if probe.audio_channels != preset.audio_channels:
            issues.append("audio_channel_count_mismatch")
    return RenderQCResult(
        passed=not issues,
        issues=tuple(issues),
        expected_frame_count=expected_frames,
        actual_frame_count=probe.frame_count,
    )


__all__ = [
    "PRESETS",
    "RenderPreset",
    "RenderProbe",
    "RenderQCResult",
    "RenderTarget",
    "build_encoder_args",
    "build_video_filter",
    "get_render_preset",
    "parse_ffprobe_payload",
    "render_target_from_profile",
    "validate_render_probe",
]
