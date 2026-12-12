"""Fail-closed bridge from the current AI EDL contract to RenderJob."""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from wedding_editor.core.creative_profiles import (
    CreativeProfile,
    build_timeline_template,
)
from wedding_editor.core.models import EDL
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineV3,
    VideoClip,
)
from wedding_editor.render.plan import (
    RenderAudioInput,
    RenderJob,
    RenderPreflightReport,
    ResolvedAudioAsset,
    ResolvedMediaAsset,
    build_render_preflight,
)
from wedding_editor.render.presets import RenderPreset


class RenderJobBuildReport(BaseModel):
    """Metadata-only result; a ready report contains an immutable RenderJob."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ready: bool
    blockers: tuple[str, ...] = ()
    job: RenderJob | None = None


def _round_fraction(value: Fraction) -> int:
    if value < 0:
        raise ValueError("sample position cannot be negative")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _unsupported_edl_features(edl: EDL) -> tuple[str, ...]:
    blockers: list[str] = []
    for index, item in enumerate(edl.items):
        if item.kind != "VIDEO":
            blockers.append(f"unsupported_edl_item_kind:{index}:{item.kind}")
        if item.track != 1:
            blockers.append(f"unsupported_edl_track:{index}:{item.track}")
        if item.speed != 1.0:
            blockers.append(f"unsupported_edl_speed:{index}")
        for edge, transition in (
            ("in", item.transition_in),
            ("out", item.transition_out),
        ):
            if transition.kind != "cut" or transition.duration_frames != 0:
                blockers.append(f"unsupported_edl_transition:{index}:{edge}")
    return tuple(blockers)


def build_render_job_from_edl(
    edl: EDL,
    *,
    profile: CreativeProfile,
    preset: RenderPreset,
    trusted_media_index: Mapping[str, ResolvedMediaAsset],
    job_id: str,
    output_path: str | Path,
    music_asset: ResolvedAudioAsset | None = None,
    music_gain_db: float = -12.0,
    apply_profile_color_look: bool = False,
    target_lufs: float | None = None,
) -> RenderJobBuildReport:
    """Adapt EDL v2 to the renderer's supported MAIN_VIDEO hard-cut subset.

    The adapter consumes only already-validated metadata. It does not open,
    hash, copy, move, rename, or modify source or output files.
    Unsupported EDL features fail closed rather than being silently dropped.
    """
    blockers = list(_unsupported_edl_features(edl))
    sequence = edl.sequence
    if (
        sequence.sequence_fps_num != profile.fps_num
        or sequence.sequence_fps_den != profile.fps_den
        or sequence.width != profile.width
        or sequence.height != profile.height
    ):
        blockers.append("edl_sequence_profile_mismatch")
    if not edl.items:
        blockers.append("edl_contains_no_items")
    if blockers:
        return RenderJobBuildReport(ready=False, blockers=tuple(blockers))

    main_track = TimelineTrack(
        track_id="edl-main-video",
        media_type="VIDEO",
        role="MAIN_VIDEO",
        index=1,
        name="AI EDL Main Video",
    )
    color_look = (
        build_timeline_template(profile).default_color_look
        if apply_profile_color_look and profile.color_look != 'neutral'
        else None
    )
    clips: list[VideoClip] = []
    for index, item in enumerate(edl.items):
        asset = trusted_media_index.get(item.media_id)
        if asset is None:
            blockers.append(f"media_id_not_resolved:{item.media_id}")
            continue
        if asset.media_id != item.media_id:
            blockers.append(f"media_index_identity_mismatch:{item.media_id}")
            continue
        if asset.media_type != "VIDEO":
            blockers.append(f"media_type_mismatch:{item.media_id}")
            continue
        if (asset.fps_num, asset.fps_den) != (item.src_fps_num, item.src_fps_den):
            blockers.append(f"source_frame_rate_mismatch:{index}")
            continue
        clips.append(
            VideoClip(
                clip_id=f"edl-item-{index:06d}",
                track_id=main_track.track_id,
                media_id=item.media_id,
                source_in_frames=item.src_in_frames,
                source_out_frames=item.src_out_frames,
                source_duration_frames=asset.duration_frames,
                source_fps_num=item.src_fps_num,
                source_fps_den=item.src_fps_den,
                record_in_frames=item.rec_in_frames,
                record_out_frames=item.rec_out_frames,
                color_look=color_look,
                enabled=True,
            )
        )
    if blockers:
        return RenderJobBuildReport(ready=False, blockers=tuple(blockers))

    try:
        timeline = TimelineV3(
            sequence=TimelineSequence(
                fps_num=sequence.sequence_fps_num,
                fps_den=sequence.sequence_fps_den,
                width=sequence.width,
                height=sequence.height,
                audio_sample_rate=sequence.audio_rate,
            ),
            tracks=(main_track,),
            clips=tuple(clips),
        )
    except ValidationError as exc:
        return RenderJobBuildReport(
            ready=False,
            blockers=(f"edl_timeline_validation_failed:{exc.error_count()}_errors",),
        )

    audio_inputs: list[RenderAudioInput] = []
    audio_blockers: list[str] = []
    for index, item in enumerate(edl.items):
        asset = trusted_media_index[item.media_id]
        for stream in asset.audio_streams:
            if stream.start_offset_samples != 0:
                audio_blockers.append(
                    f"unsupported_original_audio_start_offset:{item.media_id}:{stream.stream_id}"
                )
                continue
            source_in = _round_fraction(
                Fraction(
                    item.src_in_frames * stream.sample_rate * item.src_fps_den, item.src_fps_num
                )
            )
            source_out = _round_fraction(
                Fraction(
                    item.src_out_frames * stream.sample_rate * item.src_fps_den, item.src_fps_num
                )
            )
            if source_out > stream.duration_samples:
                audio_blockers.append(
                    f"original_audio_range_exceeds_stream:{item.media_id}:{stream.stream_id}"
                )
                continue
            audio_inputs.append(
                RenderAudioInput(
                    clip_id=f"original-audio-{index:06d}-{stream.stream_id.replace(':', '-')}",
                    media_id=item.media_id,
                    input_index=index,
                    stream_id=stream.stream_id,
                    role="ORIGINAL_AUDIO",
                    source_in_samples=source_in,
                    source_out_samples=source_out,
                    source_duration_samples=stream.duration_samples,
                    source_sample_rate=stream.sample_rate,
                    record_in_frames=item.rec_in_frames,
                    record_out_frames=item.rec_out_frames,
                )
            )

    audio_assets: tuple[ResolvedAudioAsset, ...] = ()
    if music_asset is not None:
        if not music_asset.audio_streams:
            audio_blockers.append("music_asset_has_no_audio_stream")
        else:
            music_stream = music_asset.audio_streams[0]
            if music_stream.start_offset_samples != 0:
                audio_blockers.append("unsupported_music_start_offset")
            else:
                sequence_samples = _round_fraction(
                    Fraction(
                        edl.items[-1].rec_out_frames
                        * music_stream.sample_rate
                        * edl.sequence.sequence_fps_den,
                        edl.sequence.sequence_fps_num,
                    )
                )
                source_out = min(music_stream.duration_samples, sequence_samples)
                if source_out <= 0:
                    audio_blockers.append("music_stream_has_no_usable_samples")
                else:
                    audio_assets = (
                        ResolvedAudioAsset(
                            media_id=music_asset.media_id,
                            source_path=music_asset.source_path,
                            sha256=music_asset.sha256,
                            audio_streams=music_asset.audio_streams,
                        ),
                    )
                    audio_inputs.append(
                        RenderAudioInput(
                            clip_id="selected-music",
                            media_id=music_asset.media_id,
                            input_index=len(edl.items),
                            stream_id=music_stream.stream_id,
                            role="MUSIC",
                            source_in_samples=0,
                            source_out_samples=source_out,
                            source_duration_samples=music_stream.duration_samples,
                            source_sample_rate=music_stream.sample_rate,
                            record_in_frames=0,
                            record_out_frames=edl.items[-1].rec_out_frames,
                            gain_db=music_gain_db,
                        )
                    )
    if audio_blockers:
        return RenderJobBuildReport(ready=False, blockers=tuple(audio_blockers))

    preflight: RenderPreflightReport = build_render_preflight(
        timeline,
        profile,
        preset,
        trusted_media_index,
        target_lufs=target_lufs,
    )
    if not preflight.ready or preflight.plan is None:
        return RenderJobBuildReport(ready=False, blockers=preflight.blockers)
    try:
        render_plan = preflight.plan.model_copy(
            update={"audio_assets": audio_assets, "audio_inputs": tuple(audio_inputs)}
        )
        job = RenderJob(
            job_id=job_id,
            plan=render_plan,
            output_path=str(output_path),
        )
    except ValidationError as exc:
        return RenderJobBuildReport(
            ready=False,
            blockers=(f"render_job_validation_failed:{exc.error_count()}_errors",),
        )
    return RenderJobBuildReport(ready=True, job=job)


def build_render_job_from_timeline_v3(
    timeline: TimelineV3,
    *,
    profile: CreativeProfile,
    preset: RenderPreset,
    trusted_media_index: Mapping[str, ResolvedMediaAsset],
    job_id: str,
    output_path: str | Path,
    music_asset: ResolvedAudioAsset | None = None,
    allow_transitions: bool = True,
    target_lufs: float | None = -14.0,
) -> RenderJobBuildReport:
    """Adapt a TimelineV3 contract (with transitions & ColorLook) into RenderJob."""
    video_only_tracks = tuple(
        track for track in timeline.tracks if track.role == "MAIN_VIDEO"
    )
    video_only_clips = tuple(
        clip
        for clip in timeline.clips
        if isinstance(clip, VideoClip)
        and any(track.track_id == clip.track_id for track in video_only_tracks)
    )
    video_timeline = timeline.model_copy(
        update={"tracks": video_only_tracks, "clips": video_only_clips}
    )
    preflight = build_render_preflight(
        video_timeline,
        profile,
        preset,
        trusted_media_index,
        allow_transitions=allow_transitions,
        target_lufs=target_lufs,
    )
    if not preflight.ready or preflight.plan is None:
        return RenderJobBuildReport(ready=False, blockers=preflight.blockers)

    video_index_by_media: dict[str, int] = {
        item.media_id: idx for idx, item in enumerate(preflight.plan.inputs)
    }
    audio_assets: tuple[ResolvedAudioAsset, ...] = (
        (
            ResolvedAudioAsset(
                media_id=music_asset.media_id,
                source_path=music_asset.source_path,
                sha256=music_asset.sha256,
                audio_streams=music_asset.audio_streams,
            ),
        )
        if music_asset is not None
        else ()
    )
    music_input_index = len(preflight.plan.inputs)
    audio_inputs: list[RenderAudioInput] = []
    blockers: list[str] = []
    for clip in timeline.clips:
        if not isinstance(clip, AudioClip) or not clip.enabled:
            continue
        if clip.audio_role == "ORIGINAL_AUDIO":
            input_idx = video_index_by_media.get(clip.media_id)
            if input_idx is None:
                blockers.append(f"original_audio_video_missing:{clip.clip_id}")
                continue
            audio_inputs.append(
                RenderAudioInput(
                    clip_id=clip.clip_id,
                    media_id=clip.media_id,
                    input_index=input_idx,
                    stream_id=clip.source_stream_id,
                    role="ORIGINAL_AUDIO",
                    source_in_samples=clip.source_in_samples,
                    source_out_samples=clip.source_out_samples,
                    source_duration_samples=clip.source_duration_samples,
                    source_sample_rate=clip.source_sample_rate,
                    record_in_frames=clip.record_in_frames,
                    record_out_frames=clip.record_out_frames,
                    gain_db=clip.gain_db,
                    pan=clip.pan,
                    fade_in_frames=clip.fade_in_frames,
                    fade_out_frames=clip.fade_out_frames,
                )
            )
        elif clip.audio_role == "MUSIC":
            if music_asset is None or music_asset.media_id != clip.media_id:
                blockers.append(f"music_asset_missing:{clip.media_id}")
                continue
            audio_inputs.append(
                RenderAudioInput(
                    clip_id=clip.clip_id,
                    media_id=clip.media_id,
                    input_index=music_input_index,
                    stream_id=clip.source_stream_id,
                    role="MUSIC",
                    source_in_samples=clip.source_in_samples,
                    source_out_samples=clip.source_out_samples,
                    source_duration_samples=clip.source_duration_samples,
                    source_sample_rate=clip.source_sample_rate,
                    record_in_frames=clip.record_in_frames,
                    record_out_frames=clip.record_out_frames,
                    gain_db=clip.gain_db,
                    pan=clip.pan,
                    fade_in_frames=clip.fade_in_frames,
                    fade_out_frames=clip.fade_out_frames,
                )
            )
    if blockers:
        return RenderJobBuildReport(ready=False, blockers=tuple(blockers))

    try:
        render_plan = preflight.plan.model_copy(
            update={"audio_assets": audio_assets, "audio_inputs": tuple(audio_inputs)}
        )
        job = RenderJob(job_id=job_id, plan=render_plan, output_path=str(output_path))
    except ValidationError as exc:
        return RenderJobBuildReport(
            ready=False,
            blockers=(f"render_job_validation_failed:{exc.error_count()}_errors",),
        )
    return RenderJobBuildReport(ready=True, job=job)
