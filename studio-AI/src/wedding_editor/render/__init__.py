"""Render preset and delivery-quality contracts (B9)."""

from .capabilities import (
    ExecutionRecommendation,
    MachineCapabilities,
    probe_machine,
    recommend_execution,
)
from .edl_adapter import RenderJobBuildReport, build_render_job_from_edl
from .executor import RenderExecutionResult, execute_render_job, preflight_render_capabilities
from .manager import QueueState, RenderManager, RenderQueueDocument, RenderQueueEntry
from .presets import (
    PRESETS,
    RenderPreset,
    RenderProbe,
    RenderQCResult,
    RenderTarget,
    build_encoder_args,
    build_video_filter,
    get_render_preset,
    parse_ffprobe_payload,
    render_target_from_profile,
    validate_render_probe,
)

__all__ = [
    "PRESETS",
    "RenderJobBuildReport",
    "RenderPreset",
    "RenderProbe",
    "RenderQCResult",
    "ExecutionRecommendation",
    "MachineCapabilities",
    "QueueState",
    "RenderExecutionResult",
    "RenderManager",
    "RenderQueueDocument",
    "RenderQueueEntry",
    "RenderTarget",
    "build_encoder_args",
    "build_render_job_from_edl",
    "build_video_filter",
    "get_render_preset",
    "parse_ffprobe_payload",
    "render_target_from_profile",
    "execute_render_job",
    "preflight_render_capabilities",
    "probe_machine",
    "recommend_execution",
    "validate_render_probe",
]

