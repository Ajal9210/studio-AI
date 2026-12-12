"""Pure FFmpeg filter-graph compilation for video cuts and audio mixing."""

from __future__ import annotations

import re
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.timeline_v3 import ColorLook
from wedding_editor.render.plan import RenderAudioInput, RenderPlan, RenderTransition
from wedding_editor.render.presets import RenderPreset, build_video_filter

_VIDEO_STREAM_RE = re.compile(r"^v:[0-9]+$")
_AUDIO_STREAM_RE = re.compile(r"^a:[0-9]+$")
_XFADE_MAP: dict[str, str] = {
    "dissolve": "fade",
    "fade_black": "fadeblack",
    "fade_white": "fadewhite",
    "wipe_left": "wipeleft",
    "wipe_right": "wiperight",
    "whip_pan": "slideleft",
}


class FilterGraphCompilation(BaseModel):
    """Immutable filter graph and expected output stream metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    filter_complex: str = Field(min_length=1)
    output_label: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$")
    audio_output_label: str | None = Field(default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$")
    expected_frames: int = Field(gt=0)
    expected_audio_samples: int | None = Field(default=None, gt=0)
    input_count: int = Field(gt=0)


def build_color_look_filter(look: ColorLook) -> str | None:
    """Compile a declarative ColorLook contract into deterministic FFmpeg filters."""
    if not look.enabled or look.intensity <= 0.0:
        return None
    scale = look.intensity
    brightness = max(-1.0, min(1.0, look.exposure * 0.12 * scale))
    contrast = max(0.2, min(3.0, 1.0 + look.contrast * scale))
    saturation = max(0.0, min(3.0, 1.0 + (look.saturation - 1.0) * scale))
    parts: list[str] = []
    if abs(brightness) > 1e-4 or abs(contrast - 1.0) > 1e-4 or abs(saturation - 1.0) > 1e-4:
        parts.append(
            f"eq=brightness={brightness:.4f}:contrast={contrast:.4f}:saturation={saturation:.4f}"
        )
    if abs(look.temperature) > 1e-4 or abs(look.tint) > 1e-4:
        rs = max(-0.5, min(0.5, (look.temperature / 100.0) * 0.18 * scale))
        bs = max(-0.5, min(0.5, -(look.temperature / 100.0) * 0.18 * scale))
        gs = max(-0.5, min(0.5, (look.tint / 100.0) * 0.15 * scale))
        parts.append(f"colorbalance=rs={rs:.4f}:gs={gs:.4f}:bs={bs:.4f}")
    return ",".join(parts) if parts else None


def _round_fraction(value: Fraction) -> int:
    if value < 0:
        raise ValueError("sample position cannot be negative")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _seconds(samples: int, sample_rate: int) -> str:
    return f"{samples / sample_rate:.6f}"


def _audio_source_is_trusted(plan: RenderPlan, item: RenderAudioInput) -> bool:
    input_index = item.input_index
    if input_index < len(plan.inputs):
        source = plan.inputs[input_index]
        return source.media_id == item.media_id and any(
            stream.stream_id == item.stream_id for stream in source.audio_streams
        )
    asset_index = input_index - len(plan.inputs)
    if asset_index >= len(plan.audio_assets):
        return False
    asset = plan.audio_assets[asset_index]
    return asset.media_id == item.media_id and any(
        stream.stream_id == item.stream_id for stream in asset.audio_streams
    )


def compile_main_video_filtergraph(
    plan: RenderPlan,
    preset: RenderPreset,
) -> FilterGraphCompilation:
    """Compile ordered hard cuts and optional original-audio/music mixing.

    Audio source trims use native samples. All clips are resampled to the
    preset rate, placed on the sequence sample clock, padded/trimmed to exact
    sequence length, then mixed with a peak limiter.
    """
    if plan.preset_id != preset.preset_id:
        raise ValueError("render preset does not match the immutable plan")
    if not plan.inputs:
        raise ValueError("render plan contains no video inputs")

    ordered = sorted(plan.inputs, key=lambda item: (item.record_in_frames, item.clip_id))
    if tuple(ordered) != plan.inputs:
        raise ValueError("render plan inputs must already be in record order")

    transition_by_pair: dict[tuple[str, str], RenderTransition] = {
        (tr.from_clip_id, tr.to_clip_id): tr for tr in plan.transitions
    }
    if len(transition_by_pair) != len(plan.transitions):
        raise ValueError("duplicate transition clip pair in render plan")

    graph_parts: list[str] = []
    segment_labels: list[str] = []
    video_filter = (
        f"{build_video_filter(plan.target, aspect_policy=preset.aspect_policy)},"
        "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
    )
    matched_transitions = 0

    for index, item in enumerate(ordered):
        if index == 0:
            if item.record_in_frames != 0:
                raise ValueError(
                    f"MAIN_VIDEO must be contiguous and non-overlapping at clip {item.clip_id}"
                )
        else:
            prev_item = ordered[index - 1]
            pair_tr = transition_by_pair.get((prev_item.clip_id, item.clip_id))
            if pair_tr is not None:
                overlap = prev_item.record_out_frames - item.record_in_frames
                if overlap != pair_tr.duration_frames:
                    raise ValueError(
                        f"transition overlap mismatch at clip {item.clip_id}"
                    )
                matched_transitions += 1
            elif item.record_in_frames != prev_item.record_out_frames:
                raise ValueError(
                    f"MAIN_VIDEO must be contiguous and non-overlapping at clip {item.clip_id}"
                )

        if item.source_in_frames < 0 or item.source_out_frames <= item.source_in_frames:
            raise ValueError(f"invalid source frame range for clip {item.clip_id}")
        if item.record_out_frames <= item.record_in_frames:
            raise ValueError(f"invalid record frame range for clip {item.clip_id}")
        source_frame_count = item.source_out_frames - item.source_in_frames
        expected_record_frames = _round_fraction(
            Fraction(
                source_frame_count * plan.sequence_fps_num * item.source_fps_den,
                item.source_fps_num * plan.sequence_fps_den,
            )
        )
        actual_record_frames = item.record_out_frames - item.record_in_frames
        if actual_record_frames != expected_record_frames:
            raise ValueError(f"source/record timebase duration mismatch for clip {item.clip_id}")
        if not _VIDEO_STREAM_RE.fullmatch(item.video_stream_id):
            raise ValueError(f"unsupported video stream selector for clip {item.clip_id}")

        label = f"v{index}"
        segment_labels.append(f"[{label}]")
        input_label = f"[{index}:{item.video_stream_id}]"
        clip_filter = video_filter
        if item.color_look is not None:
            look_filter = build_color_look_filter(item.color_look)
            if look_filter:
                clip_filter = f"{clip_filter},{look_filter}"
        graph_parts.append(
            f"{input_label}trim=start_frame={item.source_in_frames}:"
            f"end_frame={item.source_out_frames},"
            f"setpts=PTS-STARTPTS,{clip_filter}[{label}]"
        )

    if matched_transitions != len(plan.transitions):
        raise ValueError("render plan transitions must connect adjacent clips in record order")

    if ordered[-1].record_out_frames != plan.total_frames:
        raise ValueError("render plan total_frames must equal the end of the MAIN_VIDEO sequence")

    if len(segment_labels) == 1:
        graph_parts.append(f"{segment_labels[0]}null[vout]")
    elif not plan.transitions:
        graph_parts.append(
            "".join(segment_labels) + f"concat=n={len(segment_labels)}:v=1:a=0[vout]"
        )
    else:
        acc_label = segment_labels[0]
        last_idx = len(ordered) - 1
        for idx in range(1, len(ordered)):
            prev_item = ordered[idx - 1]
            curr_item = ordered[idx]
            pair_tr = transition_by_pair.get((prev_item.clip_id, curr_item.clip_id))
            out_tag = "[vout]" if idx == last_idx else f"[vx{idx}]"
            if pair_tr is not None:
                xfade_kind = _XFADE_MAP.get(pair_tr.kind, "fade")
                dur_sec = (
                    pair_tr.duration_frames * plan.sequence_fps_den / plan.sequence_fps_num
                )
                offset_sec = (
                    curr_item.record_in_frames * plan.sequence_fps_den / plan.sequence_fps_num
                )
                graph_parts.append(
                    f"{acc_label}{segment_labels[idx]}"
                    f"xfade=transition={xfade_kind}:duration={dur_sec:.6f}:"
                    f"offset={offset_sec:.6f}{out_tag}"
                )
            else:
                graph_parts.append(
                    f"{acc_label}{segment_labels[idx]}concat=n=2:v=1:a=0{out_tag}"
                )
            acc_label = out_tag

    active_audio = tuple(item for item in plan.audio_inputs if item.gain_db > -96.0)
    audio_label: str | None = None
    expected_audio_samples: int | None = None
    if active_audio:
        audio_rate = preset.audio_sample_rate
        expected_audio_samples = _round_fraction(
            Fraction(plan.total_frames * audio_rate * plan.sequence_fps_den, plan.sequence_fps_num)
        )
        mixed_labels: list[str] = []
        ordered_audio = sorted(
            active_audio, key=lambda item: (item.record_in_frames, item.role, item.clip_id)
        )
        for audio_index, audio_item in enumerate(ordered_audio):
            if not _AUDIO_STREAM_RE.fullmatch(audio_item.stream_id):
                raise ValueError(f"unsupported audio stream selector for clip {audio_item.clip_id}")
            if audio_item.input_index >= len(plan.inputs) + len(plan.audio_assets):
                raise ValueError(
                    f"audio input index is outside the trusted input list: {audio_item.clip_id}"
                )
            if not _audio_source_is_trusted(plan, audio_item):
                raise ValueError(
                    f"audio source identity/stream is not trusted: {audio_item.clip_id}"
                )
            if audio_item.record_out_frames > plan.total_frames:
                raise ValueError(f"audio clip exceeds sequence duration: {audio_item.clip_id}")

            source_label = f"a{audio_index}"
            mixed_labels.append(f"[{source_label}]")
            start = audio_item.source_in_samples
            end = audio_item.source_out_samples
            source_rate = audio_item.source_sample_rate
            clip_samples = _round_fraction(Fraction((end - start) * audio_rate, source_rate))
            fade_in = _round_fraction(
                Fraction(
                    audio_item.fade_in_frames * audio_rate * plan.sequence_fps_den,
                    plan.sequence_fps_num,
                )
            )
            fade_out = _round_fraction(
                Fraction(
                    audio_item.fade_out_frames * audio_rate * plan.sequence_fps_den,
                    plan.sequence_fps_num,
                )
            )
            if fade_in + fade_out > clip_samples:
                raise ValueError(f"audio fades exceed source duration: {audio_item.clip_id}")
            delay_samples = _round_fraction(
                Fraction(
                    audio_item.record_in_frames * audio_rate * plan.sequence_fps_den,
                    plan.sequence_fps_num,
                )
            )
            left = 1.0 if audio_item.pan <= 0 else 1.0 - audio_item.pan
            right = 1.0 if audio_item.pan >= 0 else 1.0 + audio_item.pan
            filters = [
                f"atrim=start_sample={start}:end_sample={end}",
                "asetpts=PTS-STARTPTS",
                f"aresample={audio_rate}:async=0:first_pts=0",
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
                f"volume={audio_item.gain_db:.3f}dB",
                f"pan=stereo|c0={left:.6f}*c0|c1={right:.6f}*c1",
            ]
            if fade_in:
                filters.append(f"afade=t=in:st=0:d={_seconds(fade_in, audio_rate)}")
            if fade_out:
                fade_start = max(0, clip_samples - fade_out)
                filters.append(
                    f"afade=t=out:st={_seconds(fade_start, audio_rate)}:"
                    f"d={_seconds(fade_out, audio_rate)}"
                )
            filters.extend(
                [
                    f"adelay=delays={delay_samples}S:all=1",
                    f"apad=whole_len={expected_audio_samples}",
                    f"atrim=end_sample={expected_audio_samples}",
                ]
            )
            graph_parts.append(
                f"[{audio_item.input_index}:{audio_item.stream_id}]"
                + ",".join(filters)
                + f"[{source_label}]"
            )
        loudnorm_part = (
            f"loudnorm=I={plan.target_lufs:.1f}:TP=-1.0:LRA=11,"
            if plan.target_lufs is not None
            else ""
        )
        graph_parts.append(
            "".join(mixed_labels)
            + f"amix=inputs={len(mixed_labels)}:duration=longest:"
            "dropout_transition=0:normalize=0,"
            f"{loudnorm_part}alimiter=limit=0.95:attack=5:release=50[aout]"
        )
        audio_label = "aout"

    return FilterGraphCompilation(
        filter_complex=";".join(graph_parts),
        output_label="vout",
        audio_output_label=audio_label,
        expected_frames=plan.total_frames,
        expected_audio_samples=expected_audio_samples,
        input_count=len(plan.inputs) + len(plan.audio_assets),
    )
