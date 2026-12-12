import pytest
from pydantic import ValidationError

from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.render.presets import (
    PRESETS,
    RenderPreset,
    RenderProbe,
    RenderTarget,
    build_encoder_args,
    build_video_filter,
    get_render_preset,
    parse_ffprobe_payload,
    render_target_from_profile,
    validate_render_probe,
)


def _probe(preset_id: str = "h264_delivery") -> RenderProbe:
    preset = get_render_preset(preset_id)
    profile = load_profile_catalog().get("wedding_cinematic")
    target = render_target_from_profile(profile)
    codec = {"libx264": "h264", "libx265": "hevc", "prores_ks": "prores"}[
        preset.video_encoder
    ]
    return RenderProbe(
        container=preset.container,
        video_codec=codec,
        width=target.width,
        height=target.height,
        fps_num=target.fps_num,
        fps_den=target.fps_den,
        frame_count=2500,
        duration_seconds=100.0,
        pixel_format=preset.pixel_format,
        color_primaries="bt709",
        color_transfer="bt709",
        color_space="bt709",
        color_range="tv",
        audio_codec=preset.audio_encoder,
        audio_sample_rate=48000,
        audio_channels=2,
    )


def test_preset_catalog_contains_delivery_and_master_options() -> None:
    assert {preset.preset_id for preset in PRESETS} == {
        "h264_preview",
        "h264_delivery",
        "h264_high_quality",
        "hevc_compact",
        "prores_422_hq_master",
    }


def test_unknown_preset_fails_closed() -> None:
    with pytest.raises(ValueError, match="Unknown render preset"):
        get_render_preset("unlisted_preset")


def test_h264_delivery_args_use_aac_48khz_and_faststart() -> None:
    args = build_encoder_args(get_render_preset("h264_delivery"))
    assert args[args.index("-c:v") + 1] == "libx264"
    assert args[args.index("-crf") + 1] == "20"
    assert args[args.index("-c:a") + 1] == "aac"
    assert args[args.index("-ar") + 1] == "48000"
    assert "+faststart" in args


def test_prores_master_uses_10bit_422_and_pcm24() -> None:
    args = build_encoder_args(get_render_preset("prores_422_hq_master"))
    assert args[args.index("-profile:v") + 1] == "3"
    assert args[args.index("-pix_fmt") + 1] == "yuv422p10le"
    assert args[args.index("-c:a") + 1] == "pcm_s24le"
    assert "-movflags" not in args


def test_profile_render_target_uses_profile_dimensions_and_rational_fps() -> None:
    profile = load_profile_catalog().get("social_reels")
    target = render_target_from_profile(profile)
    assert target.profile_id == "social_reels"
    assert (target.width, target.height) == (1080, 1920)
    assert target.fps_num == profile.fps_num
    assert target.fps_den == profile.fps_den


def test_fit_pad_filter_preserves_source_aspect_and_profile_fps() -> None:
    target = render_target_from_profile(load_profile_catalog().get("social_reels"))
    video_filter = build_video_filter(target, aspect_policy="fit_pad")
    assert "force_original_aspect_ratio=decrease" in video_filter
    assert "pad=1080:1920" in video_filter
    assert video_filter.endswith(f"fps={target.fps_num}/{target.fps_den}")


def test_fill_crop_filter_uses_profile_canvas() -> None:
    target = render_target_from_profile(load_profile_catalog().get("wedding_cinematic"))
    video_filter = build_video_filter(target, aspect_policy="fill_crop")
    assert "force_original_aspect_ratio=increase" in video_filter
    assert "crop=1920:1080" in video_filter


def test_render_qc_accepts_matching_delivery_probe() -> None:
    result = validate_render_probe(
        _probe(),
        get_render_preset("h264_delivery"),
        render_target_from_profile(load_profile_catalog().get("wedding_cinematic")),
        expected_duration_seconds=100.0,
    )
    assert result.passed is True
    assert result.issues == ()


def test_render_qc_reports_codec_resolution_color_and_audio_mismatches() -> None:
    probe = _probe().model_copy(
        update={
            "video_codec": "hevc",
            "width": 1280,
            "color_space": "smpte170m",
            "audio_sample_rate": 44100,
        }
    )
    result = validate_render_probe(
        probe,
        get_render_preset("h264_delivery"),
        render_target_from_profile(load_profile_catalog().get("wedding_cinematic")),
        expected_duration_seconds=100.0,
    )
    assert result.passed is False
    assert {
        "video_codec_mismatch",
        "resolution_mismatch",
        "color_space_mismatch",
        "audio_sample_rate_mismatch",
    }.issubset(result.issues)


def test_render_qc_can_allow_no_audio_when_project_has_no_audio() -> None:
    probe = _probe().model_copy(
        update={
            "audio_codec": None,
            "audio_sample_rate": None,
            "audio_channels": None,
        }
    )
    result = validate_render_probe(
        probe,
        get_render_preset("h264_delivery"),
        render_target_from_profile(load_profile_catalog().get("wedding_cinematic")),
        expected_duration_seconds=100.0,
        audio_required=False,
    )
    assert result.passed is True


def test_render_preset_rejects_inconsistent_prores_delivery_settings() -> None:
    with pytest.raises(ValidationError, match="ProRes master requires"):
        RenderPreset(
            preset_id="invalid_prores",
            name="Invalid ProRes",
            container="mov",
            video_encoder="prores_ks",
            prores_profile=3,
            pixel_format="yuv420p",
            audio_encoder="aac",
            audio_bitrate_kbps=192,
            faststart=False,
        )


def test_render_qc_rejects_invalid_expected_duration() -> None:
    with pytest.raises(ValueError, match="finite positive"):
        validate_render_probe(
            _probe(),
            get_render_preset("h264_delivery"),
            render_target_from_profile(load_profile_catalog().get("wedding_cinematic")),
            expected_duration_seconds=float("nan"),
        )


def test_render_target_rejects_odd_dimensions_for_chroma_subsampling() -> None:
    with pytest.raises(ValidationError, match="even output dimensions"):
        RenderTarget(
            profile_id="custom_flexible",
            width=1921,
            height=1080,
            fps_num=25,
            fps_den=1,
        )


def test_preview_preset_is_fast_and_uses_small_aac_audio() -> None:
    preset = get_render_preset("h264_preview")
    args = build_encoder_args(preset)
    assert preset.crf == 23
    assert preset.encoder_speed == "veryfast"
    assert args[args.index("-b:a") + 1] == "128k"


def test_parse_ffprobe_payload_normalizes_video_and_audio_metadata() -> None:
    probe = parse_ffprobe_payload(
        {
            "format": {"duration": "2.0"},
            "streams": [
                {
                    "codec_type": "video",
                    "codec_name": "h264",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "30000/1001",
                    "nb_read_frames": "60",
                    "pix_fmt": "yuv420p",
                    "color_primaries": "bt709",
                    "color_transfer": "bt709",
                    "color_space": "bt709",
                    "color_range": "tv",
                },
                {
                    "codec_type": "audio",
                    "codec_name": "aac",
                    "sample_rate": "48000",
                    "channels": 2,
                },
            ],
        },
        container="mp4",
    )
    assert (probe.fps_num, probe.fps_den) == (30000, 1001)
    assert probe.audio_codec == "aac"
    assert probe.audio_sample_rate == 48000
    assert probe.audio_channels == 2


def test_parse_ffprobe_payload_rejects_missing_video_stream() -> None:
    with pytest.raises(ValueError, match="no video stream"):
        parse_ffprobe_payload(
            {"format": {"duration": "2.0"}, "streams": []},
            container="mp4",
        )
