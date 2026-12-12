"""Tests for FFmpeg xfade transitions and EBU R128 loudnorm compilation."""

from __future__ import annotations

import pytest

from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.timeline_v3 import (
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)
from wedding_editor.render.filtergraph import compile_main_video_filtergraph
from wedding_editor.render.plan import (
    RenderAudioInput,
    RenderInput,
    RenderPlan,
    RenderTransition,
    ResolvedAudioAsset,
    ResolvedAudioStream,
    ResolvedMediaAsset,
    build_render_preflight,
)
from wedding_editor.render.presets import RenderTarget, get_render_preset


def _profile():
    return load_profile_catalog().get("wedding_cinematic")


def _two_clip_dissolve_timeline() -> TimelineV3:
    profile = _profile()
    return TimelineV3(
        sequence=TimelineSequence(
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        tracks=(
            TimelineTrack(
                track_id="main",
                media_type="VIDEO",
                role="MAIN_VIDEO",
                index=1,
                name="Main",
            ),
        ),
        clips=(
            VideoClip(
                clip_id="c1",
                track_id="main",
                media_id="m1",
                source_in_frames=0,
                source_out_frames=100,
                source_duration_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=100,
            ),
            VideoClip(
                clip_id="c2",
                track_id="main",
                media_id="m2",
                source_in_frames=0,
                source_out_frames=100,
                source_duration_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=85,
                record_out_frames=185,
            ),
        ),
        transitions=(
            TimelineTransition(
                transition_id="tr-1",
                from_clip_id="c1",
                to_clip_id="c2",
                kind="dissolve",
                duration_frames=15,
            ),
        ),
    )


def _assets() -> dict[str, ResolvedMediaAsset]:
    return {
        mid: ResolvedMediaAsset(
            media_id=mid,
            media_type="VIDEO",
            source_path=rf"C:\Synthetic\{mid}.mp4",
            sha256="a" * 64,
            duration_frames=100,
            fps_num=25,
            fps_den=1,
            video_stream_id="v:0",
        )
        for mid in ("m1", "m2")
    }


def test_preflight_requires_opt_in_for_transitions() -> None:
    blocked = build_render_preflight(
        _two_clip_dissolve_timeline(),
        _profile(),
        get_render_preset("h264_delivery"),
        _assets(),
    )
    assert blocked.ready is False
    assert "transitions_not_supported_in_render_v1" in blocked.blockers


def test_preflight_and_filtergraph_compile_xfade_and_loudnorm() -> None:
    preset = get_render_preset("h264_delivery")
    report = build_render_preflight(
        _two_clip_dissolve_timeline(),
        _profile(),
        preset,
        _assets(),
        allow_transitions=True,
        target_lufs=-14.0,
    )
    assert report.ready is True
    assert report.plan is not None
    assert len(report.plan.transitions) == 1
    assert report.plan.target_lufs == -14.0

    music = ResolvedAudioAsset(
        media_id="music-1",
        source_path=r"C:\Synthetic\music.wav",
        sha256="b" * 64,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=480000,
            ),
        ),
    )
    plan_with_audio = report.plan.model_copy(
        update={
            "audio_assets": (music,),
            "audio_inputs": (
                RenderAudioInput(
                    clip_id="bg-music",
                    media_id="music-1",
                    input_index=2,
                    stream_id="a:0",
                    role="MUSIC",
                    source_in_samples=0,
                    source_out_samples=355200,
                    source_duration_samples=480000,
                    source_sample_rate=48000,
                    record_in_frames=0,
                    record_out_frames=185,
                    gain_db=-10.0,
                ),
            ),
        }
    )
    graph = compile_main_video_filtergraph(plan_with_audio, preset)
    assert graph.expected_frames == 185
    assert "xfade=transition=fade:duration=0.600000:offset=3.400000[vout]" in graph.filter_complex
    assert "loudnorm=I=-14.0:TP=-1.0:LRA=11" in graph.filter_complex
    assert "alimiter=limit=0.95" in graph.filter_complex


def test_filtergraph_chains_mixed_xfade_and_hard_cut() -> None:
    inputs = (
        RenderInput(
            clip_id="c1",
            media_id="m1",
            source_path=r"C:\Synthetic\m1.mp4",
            source_sha256="a" * 64,
            video_stream_id="v:0",
            source_in_frames=0,
            source_out_frames=100,
            source_fps_num=25,
            source_fps_den=1,
            record_in_frames=0,
            record_out_frames=100,
        ),
        RenderInput(
            clip_id="c2",
            media_id="m2",
            source_path=r"C:\Synthetic\m2.mp4",
            source_sha256="b" * 64,
            video_stream_id="v:0",
            source_in_frames=0,
            source_out_frames=100,
            source_fps_num=25,
            source_fps_den=1,
            record_in_frames=85,
            record_out_frames=185,
        ),
        RenderInput(
            clip_id="c3",
            media_id="m3",
            source_path=r"C:\Synthetic\m3.mp4",
            source_sha256="c" * 64,
            video_stream_id="v:0",
            source_in_frames=0,
            source_out_frames=50,
            source_fps_num=25,
            source_fps_den=1,
            record_in_frames=185,
            record_out_frames=235,
        ),
    )
    plan = RenderPlan(
        profile_id="wedding_cinematic",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="wedding_cinematic",
            width=1920,
            height=1080,
            fps_num=25,
            fps_den=1,
        ),
        sequence_fps_num=25,
        sequence_fps_den=1,
        total_frames=235,
        inputs=inputs,
        transitions=(
            RenderTransition(
                transition_id="tr-1",
                from_clip_id="c1",
                to_clip_id="c2",
                kind="fade_black",
                duration_frames=15,
            ),
        ),
    )
    graph = compile_main_video_filtergraph(plan, get_render_preset("h264_delivery"))
    assert "xfade=transition=fadeblack:duration=0.600000:offset=3.400000[vx1]" in (
        graph.filter_complex
    )
    assert "[vx1][v2]concat=n=2:v=1:a=0[vout]" in graph.filter_complex


def test_filtergraph_rejects_unmatched_transition_pair() -> None:
    plan = RenderPlan(
        profile_id="wedding_cinematic",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="wedding_cinematic",
            width=1920,
            height=1080,
            fps_num=25,
            fps_den=1,
        ),
        sequence_fps_num=25,
        sequence_fps_den=1,
        total_frames=100,
        inputs=(
            RenderInput(
                clip_id="c1",
                media_id="m1",
                source_path=r"C:\Synthetic\m1.mp4",
                source_sha256="a" * 64,
                video_stream_id="v:0",
                source_in_frames=0,
                source_out_frames=100,
                source_fps_num=25,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=100,
            ),
        ),
        transitions=(
            RenderTransition(
                transition_id="tr-bad",
                from_clip_id="c1",
                to_clip_id="missing",
                kind="dissolve",
                duration_frames=15,
            ),
        ),
    )
    with pytest.raises(ValueError, match="adjacent"):
        compile_main_video_filtergraph(plan, get_render_preset("h264_delivery"))


def test_filtergraph_compiles_whip_pan_transition() -> None:
    profile = load_profile_catalog().get("social_reels")
    timeline = TimelineV3(
        sequence=TimelineSequence(
            fps_num=profile.fps_num,
            fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
        ),
        tracks=(
            TimelineTrack(
                track_id="main",
                media_type="VIDEO",
                role="MAIN_VIDEO",
                index=1,
                name="Main",
            ),
        ),
        clips=(
            VideoClip(
                clip_id="c1",
                track_id="main",
                media_id="m1",
                source_in_frames=0,
                source_out_frames=60,
                source_duration_frames=60,
                source_fps_num=30,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=60,
            ),
            VideoClip(
                clip_id="c2",
                track_id="main",
                media_id="m2",
                source_in_frames=0,
                source_out_frames=60,
                source_duration_frames=60,
                source_fps_num=30,
                source_fps_den=1,
                record_in_frames=54,
                record_out_frames=114,
            ),
        ),
        transitions=(
            TimelineTransition(
                transition_id="tr-whip",
                from_clip_id="c1",
                to_clip_id="c2",
                kind="whip_pan",
                duration_frames=6,
            ),
        ),
    )
    assets = {
        mid: ResolvedMediaAsset(
            media_id=mid,
            media_type="VIDEO",
            source_path=rf"C:\Synthetic\{mid}.mp4",
            sha256="a" * 64,
            duration_frames=60,
            fps_num=30,
            fps_den=1,
            video_stream_id="v:0",
        )
        for mid in ("m1", "m2")
    }
    preset = get_render_preset("h264_delivery")
    report = build_render_preflight(
        timeline,
        profile,
        preset,
        assets,
        allow_transitions=True,
    )
    assert report.ready is True
    assert report.plan is not None
    graph = compile_main_video_filtergraph(report.plan, preset)
    assert "xfade=transition=slideleft" in graph.filter_complex
