"""PySceneDetect adapter. It never writes source media or detector statistics."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from scenedetect import ContentDetector, SceneManager, open_video  # type: ignore[import-untyped]

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import MediaFile, Shot
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.source_reader import SourceReader

from .scene_params import SceneParams


def detect_shots(
    path: Path,
    media: MediaFile,
    params: SceneParams,
    *,
    policy: ProtectionPolicy,
    source_reader: SourceReader,
) -> tuple[Shot, ...]:
    """Detect half-open frame ranges with pre/post SHA-256 verification.

    OpenCV opens by path, not SourceReader's verified handle. Pre/post hashing
    cannot eliminate the hash-to-open race; source must not be concurrently changed.
    """
    source = path.resolve()
    if policy.role_of(source) is not PathRole.SOURCE:
        raise MediaError(f"Scene detector refused a non-source path: {path}")
    before = source_reader.check(source)
    manager = SceneManager()
    manager.add_detector(
        ContentDetector(threshold=params.threshold, min_scene_len=params.min_scene_len)
    )
    video = None
    try:
        video = open_video(
            str(source), framerate=Fraction(media.fps_num, media.fps_den), backend="opencv"
        )
        manager.detect_scenes(video, frame_skip=0, show_progress=False)
        boundaries = manager.get_scene_list(start_in_scene=True)
        if not boundaries:
            raise MediaError(f"Scene detector returned no scenes: {media.path}")
        shots: list[Shot] = []
        cursor = 0
        for index, (start_time, end_time) in enumerate(boundaries):
            start, end = int(start_time.frame_num), int(end_time.frame_num)
            if start != cursor or end <= start:
                raise MediaError(f"Invalid scene boundary at index {index}: [{start}, {end})")
            shots.append(
                Shot(
                    id=f"{media.id}-{index:04d}",
                    media_id=media.id,
                    start_frame=start,
                    end_frame=end,
                    scene_score=0.0,
                )
            )
            cursor = end
        if cursor != media.duration_frames:
            raise MediaError(
                f"Detected duration mismatch for {media.path}: {cursor} != {media.duration_frames}"
            )
        after = source_reader.check(source)
        if before.sha256 != after.sha256 or before.mtime_ns != after.mtime_ns:
            raise MediaError(f"Source changed during scene detection: {media.path}")
        return tuple(shots)
    except MediaError:
        raise
    except Exception as exc:
        raise MediaError(f"Scene detection failed for {media.path}", hint=str(exc)) from exc
    finally:
        if video is not None:
            close = getattr(video, "close", None)
            if callable(close):
                close()
