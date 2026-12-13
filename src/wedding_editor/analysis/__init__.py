"""Scene-analysis domain package."""

from .media_model import build_media_file
from .multicam_sync_map import SyncEdge, resolve_sync_anchors
from .multicam_timeline import (
    MultiCamTimelinePlan,
    SyncAnchor,
    TimelinePlacement,
    build_multicam_timeline_plan,
)
from .runner import run_scene_detection
from .scene_detector import detect_shots
from .scene_params import SceneParams, params_from_config
from .shots_io import ShotsDocument, merge_shards, read_shard, write_shard
from .timebase import duration_frames_from, frame_to_seconds, normalize_rational, seconds_to_frame

__all__ = [
    "MultiCamTimelinePlan",
    "SyncAnchor",
    "SyncEdge",
    "TimelinePlacement",
    "SceneParams",
    "ShotsDocument",
    "build_media_file",
    "build_multicam_timeline_plan",
    "detect_shots",
    "duration_frames_from",
    "frame_to_seconds",
    "merge_shards",
    "normalize_rational",
    "params_from_config",
    "read_shard",
    "run_scene_detection",
    "resolve_sync_anchors",
    "seconds_to_frame",
    "write_shard",
]
