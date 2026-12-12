"""Translate project AnalysisConfig into explicit PySceneDetect parameters."""

from __future__ import annotations

from dataclasses import dataclass

from wedding_editor.core.config import AnalysisConfig


@dataclass(frozen=True, slots=True)
class SceneParams:
    threshold: float
    min_scene_len: int
    frame_skip: int = 0
    start_in_scene: bool = True

    def __post_init__(self) -> None:
        if self.threshold <= 0 or self.min_scene_len < 0:
            raise ValueError("Invalid scene detector parameters.")
        if self.frame_skip != 0:
            raise ValueError("frame_skip must be 0 for exact frame boundaries.")
        if not self.start_in_scene:
            raise ValueError("start_in_scene must be True to retain static opening scenes.")


def params_from_config(config: AnalysisConfig) -> SceneParams:
    return SceneParams(threshold=config.scene_threshold, min_scene_len=config.min_shot_frames)
