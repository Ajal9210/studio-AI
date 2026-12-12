"""Synthetic-only tests for profile-aware local render capability advice."""

from __future__ import annotations

from wedding_editor.render.capabilities import (
    GPUDevice,
    MachineCapabilities,
    WorkloadClass,
    recommend_execution,
)

_GIB = 1024**3


def _machine(**overrides: object) -> MachineCapabilities:
    values: dict[str, object] = {
        "platform": "nt",
        "cpu_logical_cores": 8,
        "ram_total_bytes": 16 * _GIB,
        "ram_available_bytes": 8 * _GIB,
        "output_disk_free_bytes": 200 * _GIB,
        "gpus": (
            GPUDevice(
                name="Synthetic NVIDIA GPU",
                vendor="nvidia",
                dedicated_memory_bytes=8 * _GIB,
            ),
        ),
        "ffmpeg_available": True,
        "ffmpeg_encoders": ("h264_nvenc", "libx264"),
        "premiere_pro_found": True,
        "media_encoder_found": True,
    }
    values.update(overrides)
    return MachineCapabilities.model_validate(values)


def test_premiere_and_media_encoder_are_preferred_when_both_exist() -> None:
    recommendation = recommend_execution("wedding_cinematic", _machine())

    assert recommendation.preferred_render_path == "premiere_media_encoder"
    assert recommendation.workload is WorkloadClass.HEAVY
    assert recommendation.preferred_video_encoder == "libx264"
    assert recommendation.hardware_encoder_candidates == ("h264_nvenc",)
    assert "hardware_encoder_candidate_not_runtime_verified" in recommendation.warnings


def test_ffmpeg_is_local_fallback_when_adobe_export_path_is_missing() -> None:
    recommendation = recommend_execution(
        "social_reels",
        _machine(media_encoder_found=False),
    )

    assert recommendation.preferred_render_path == "ffmpeg_local"
    assert recommendation.workload is WorkloadClass.LIGHT


def test_missing_local_render_tools_are_reported_without_cloud_requirement() -> None:
    recommendation = recommend_execution(
        "commercial_brand",
        _machine(
            ffmpeg_available=False,
            ffmpeg_encoders=(),
            premiere_pro_found=False,
            media_encoder_found=False,
        ),
    )

    assert recommendation.preferred_render_path == "unavailable"
    assert recommendation.cloud_required is False
    assert recommendation.final_quality_reduced is False
    assert "no_supported_local_render_path_detected" in recommendation.warnings


def test_low_resource_heavy_profile_suggests_preview_proxy_only() -> None:
    recommendation = recommend_execution(
        "automotive_dynamic",
        _machine(
            cpu_logical_cores=4,
            ram_total_bytes=8 * _GIB,
            ram_available_bytes=2 * _GIB,
            gpus=(),
        ),
    )

    assert recommendation.resource_tier == "entry"
    assert recommendation.preview_proxy_recommended is True
    assert recommendation.final_quality_reduced is False
    assert "consider_explicit_preview_proxy_mode" in recommendation.warnings


def test_low_disk_space_is_a_warning_not_an_automatic_quality_change() -> None:
    recommendation = recommend_execution(
        "product_showcase",
        _machine(output_disk_free_bytes=4 * _GIB),
    )

    assert "low_output_disk_space" in recommendation.warnings
    assert recommendation.final_quality_reduced is False


def test_unknown_profile_is_not_silently_mapped_to_a_known_profile() -> None:
    recommendation = recommend_execution("future_profile", _machine())

    assert recommendation.workload is WorkloadClass.BALANCED
    assert "unknown_profile_using_balanced_advisory" in recommendation.warnings


def test_hardware_encoder_is_selected_only_after_runtime_verification() -> None:
    recommendation = recommend_execution(
        "automotive_dynamic",
        _machine(hardware_encoder_runtime_verified=True),
    )

    assert recommendation.preferred_video_encoder == "h264_nvenc"
    assert "hardware_encoder_candidate_not_runtime_verified" not in recommendation.warnings



def test_preflight_render_capabilities_uses_job_profile() -> None:
    from wedding_editor.render.executor import preflight_render_capabilities
    from wedding_editor.render.plan import RenderInput, RenderJob, RenderPlan
    from wedding_editor.render.presets import RenderTarget

    plan = RenderPlan(
        profile_id="social_reels",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="social_reels",
            width=1080,
            height=1920,
            fps_num=30,
            fps_den=1,
        ),
        sequence_fps_num=30,
        sequence_fps_den=1,
        total_frames=30,
        inputs=(
            RenderInput(
                clip_id="c1",
                media_id="m1",
                source_path="C:/synthetic/c1.mp4",
                source_sha256="a" * 64,
                video_stream_id="v:0",
                source_in_frames=0,
                source_out_frames=30,
                source_fps_num=30,
                source_fps_den=1,
                record_in_frames=0,
                record_out_frames=30,
            ),
        ),
    )
    job = RenderJob(job_id="cap_job", plan=plan, output_path="C:/output/cap.mp4")
    rec = preflight_render_capabilities(job, capabilities=_machine(media_encoder_found=False))
    assert rec.profile_id == "social_reels"
    assert rec.preferred_render_path == "ffmpeg_local"
