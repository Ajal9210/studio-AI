import pytest

from wedding_editor.render.filtergraph import compile_main_video_filtergraph
from wedding_editor.render.plan import (
    RenderAudioInput,
    RenderInput,
    RenderPlan,
    ResolvedAudioAsset,
    ResolvedAudioStream,
)
from wedding_editor.render.presets import RenderTarget, get_render_preset


def _input(
    clip_id: str,
    *,
    record_in: int = 0,
    record_out: int = 100,
    source_in: int = 10,
    source_out: int = 110,
    stream: str = "v:0",
) -> RenderInput:
    return RenderInput(
        clip_id=clip_id,
        media_id=f"media-{clip_id}",
        source_path=rf"C:\Synthetic\{clip_id}.mp4",
        source_sha256="a" * 64,
        video_stream_id=stream,
        source_in_frames=source_in,
        source_out_frames=source_out,
        source_fps_num=25,
        source_fps_den=1,
        record_in_frames=record_in,
        record_out_frames=record_out,
    )


def _plan(
    *inputs: RenderInput,
    total_frames: int | None = None,
    sequence_fps_num: int = 25,
) -> RenderPlan:
    return RenderPlan(
        profile_id="wedding_cinematic",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="wedding_cinematic",
            width=1920,
            height=1080,
            fps_num=sequence_fps_num,
            fps_den=1,
        ),
        sequence_fps_num=sequence_fps_num,
        sequence_fps_den=1,
        total_frames=total_frames if total_frames is not None else inputs[-1].record_out_frames,
        inputs=tuple(inputs),
    )


def test_compiler_creates_single_clip_normalized_filter_graph() -> None:
    result = compile_main_video_filtergraph(
        _plan(_input("one")),
        get_render_preset("h264_delivery"),
    )
    assert result.input_count == 1
    assert result.expected_frames == 100
    assert result.output_label == "vout"
    assert "[0:v:0]trim=start_frame=10:end_frame=110" in result.filter_complex
    assert "scale=1920:1080" in result.filter_complex
    assert "fps=25/1" in result.filter_complex
    assert (
        "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
        in result.filter_complex
    )
    assert result.filter_complex.endswith("[v0]null[vout]")


def test_compiler_concatenates_ordered_hard_cut_clips() -> None:
    result = compile_main_video_filtergraph(
        _plan(
            _input("one"),
            _input("two", record_in=100, record_out=175, source_in=20, source_out=95),
        ),
        get_render_preset("h264_delivery"),
    )
    assert result.input_count == 2
    assert result.expected_frames == 175
    assert "[1:v:0]trim=start_frame=20:end_frame=95" in result.filter_complex
    assert "[v0][v1]concat=n=2:v=1:a=0[vout]" in result.filter_complex


def test_compiler_rejects_gaps_and_overlaps() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        compile_main_video_filtergraph(
            _plan(_input("one"), _input("two", record_in=101, record_out=176)),
            get_render_preset("h264_delivery"),
        )
    with pytest.raises(ValueError, match="contiguous"):
        compile_main_video_filtergraph(
            _plan(_input("one"), _input("two", record_in=99, record_out=174)),
            get_render_preset("h264_delivery"),
        )


def test_compiler_rejects_preset_mismatch() -> None:
    with pytest.raises(ValueError, match="does not match"):
        compile_main_video_filtergraph(
            _plan(_input("one")),
            get_render_preset("h264_preview"),
        )


def test_compiler_rejects_unsafe_stream_selector() -> None:
    with pytest.raises(ValueError, match="stream selector"):
        compile_main_video_filtergraph(
            _plan(_input("one", stream="v:0]evil;")),
            get_render_preset("h264_delivery"),
        )


def test_compiler_rejects_frame_count_mismatch() -> None:
    with pytest.raises(ValueError, match="total_frames"):
        compile_main_video_filtergraph(
            _plan(_input("one"), total_frames=99),
            get_render_preset("h264_delivery"),
        )


def test_compiler_rejects_source_record_duration_mismatch() -> None:
    with pytest.raises(ValueError, match="duration mismatch"):
        compile_main_video_filtergraph(
            _plan(_input("one", source_out=111)),
            get_render_preset("h264_delivery"),
        )


def test_compiler_converts_native_25fps_source_to_30fps_sequence() -> None:
    result = compile_main_video_filtergraph(
        _plan(
            _input("one", record_in=0, record_out=240, source_in=0, source_out=200),
            sequence_fps_num=30,
        ),
        get_render_preset("h264_delivery"),
    )

    assert result.expected_frames == 240
    assert "trim=start_frame=0:end_frame=200" in result.filter_complex
    assert "fps=30/1" in result.filter_complex


def test_compiler_rejects_wrong_duration_after_fps_conversion() -> None:
    with pytest.raises(ValueError, match="timebase duration mismatch"):
        compile_main_video_filtergraph(
            _plan(
                _input("one", record_in=0, record_out=241, source_in=0, source_out=200),
                sequence_fps_num=30,
            ),
            get_render_preset("h264_delivery"),
        )


def test_compiler_mixes_original_audio_and_music_on_sequence_sample_clock() -> None:
    video = _input("one")
    video = video.model_copy(
        update={
            "audio_streams": (
                ResolvedAudioStream(
                    stream_id="a:0",
                    sample_rate=48000,
                    channels=2,
                    duration_samples=192000,
                ),
            )
        }
    )
    music = ResolvedAudioAsset(
        media_id="music-1",
        source_path=r"C:\Synthetic\music.wav",
        sha256="b" * 64,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=96000,
            ),
        ),
    )
    plan = _plan(video).model_copy(
        update={
            "audio_assets": (music,),
            "audio_inputs": (
                RenderAudioInput(
                    clip_id="original-1",
                    media_id="media-one",
                    input_index=0,
                    stream_id="a:0",
                    role="ORIGINAL_AUDIO",
                    source_in_samples=0,
                    source_out_samples=192000,
                    source_duration_samples=192000,
                    source_sample_rate=48000,
                    record_in_frames=0,
                    record_out_frames=100,
                ),
                RenderAudioInput(
                    clip_id="music-1",
                    media_id="music-1",
                    input_index=1,
                    stream_id="a:0",
                    role="MUSIC",
                    source_in_samples=0,
                    source_out_samples=96000,
                    source_duration_samples=96000,
                    source_sample_rate=48000,
                    record_in_frames=0,
                    record_out_frames=100,
                    gain_db=-12.0,
                ),
            ),
        }
    )

    result = compile_main_video_filtergraph(plan, get_render_preset("h264_delivery"))

    assert result.input_count == 2
    assert result.audio_output_label == "aout"
    assert result.expected_audio_samples == 192000
    assert "[0:a:0]atrim=start_sample=0:end_sample=192000" in result.filter_complex
    assert "[1:a:0]atrim=start_sample=0:end_sample=96000" in result.filter_complex
    assert "volume=-12.000dB" in result.filter_complex
    assert "pan=stereo|c0=1.000000*c0|c1=1.000000*c1" in result.filter_complex
    assert "adelay=delays=0S:all=1" in result.filter_complex
    assert "amix=inputs=2" in result.filter_complex
    assert "alimiter=limit=0.95" in result.filter_complex
