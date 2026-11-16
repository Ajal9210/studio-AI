"""Konfiguratsiya (YAML + pydantic validatsiya).

Barcha sozlamalar bitta joyda. Noma'lum kalitlar xato beradi (``extra="forbid"``) —
bu "jimgina e'tiborsiz qoldirilgan sozlama" xatolarining oldini oladi.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .errors import ConfigError
from .paths import is_drive_root, overlaps

__all__ = [
    "PROJECT_ROOT",
    "AnalysisConfig",
    "AppConfig",
    "ExportConfig",
    "ProxyConfig",
    "SyncConfig",
    "load_config",
]

# src/wedding_editor/core/config.py -> [0]=core [1]=wedding_editor [2]=src [3]=project root
PROJECT_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ProxyConfig(_Strict):
    """1080p proksi generatsiyasi (6 GB VRAM uchun majburiy)."""

    enabled: bool = True
    width: int = Field(default=1920, gt=0)
    codec: str = "dnxhr_lb"


class AnalysisConfig(_Strict):
    """Tahlil parametrlari — barchasi 480 px ishchi kenglikda."""

    work_width: int = Field(default=480, gt=0)
    scene_threshold: float = Field(default=30.0, gt=0)
    min_shot_frames: int = Field(default=20, ge=0)
    sample_stride: int = Field(default=5, gt=0)


class SyncConfig(_Strict):
    """Audio sinxronizatsiya parametrlari."""

    sample_rate: int = Field(default=16000, gt=0)
    coarse_window_s: float = Field(default=600.0, gt=0)
    fine_window_s: float = Field(default=2.0, gt=0)
    min_confidence_db: float = Field(default=8.0, gt=0)
    drift_window_s: float = Field(default=60.0, gt=0)
    drift_step_s: float = Field(default=30.0, gt=0)


class ExportConfig(_Strict):
    """Premiere Pro 2023 uchun XML eksport sozlamalari."""

    nle: str = "premiere"
    sequence_fps_num: int = Field(default=25, gt=0)
    sequence_fps_den: int = Field(default=1, gt=0)
    width: int = Field(default=1920, gt=0)
    height: int = Field(default=1080, gt=0)
    audio_rate: int = Field(default=48000, gt=0)


class AppConfig(_Strict):
    """Ilovaning to'liq konfiguratsiyasi."""

    project_root: Path = PROJECT_ROOT
    tools_dir: Path | None = None
    source_roots: tuple[Path, ...] = ()
    output_root: Path | None = None
    proxy: ProxyConfig = Field(default_factory=ProxyConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)
    sync: SyncConfig = Field(default_factory=SyncConfig)
    export: ExportConfig = Field(default_factory=ExportConfig)

    @model_validator(mode="after")
    def _check_protection_roles(self) -> Self:
        """Manba va output bir-birining ichida bo'lmasligi shart.

        Bu — konfiguratsiya darajasidagi birinchi to'siq; to'liq tekshiruv
        (papkalar mavjudmi, tools bilan kesishmaydimi) ``policy`` da.
        """
        root = self.output_root
        if root is None:
            return self
        if is_drive_root(root):
            raise ValueError(f"Output ildizi disk ildizi bo'la olmaydi: {root}")
        for source in self.source_roots:
            if overlaps(source, root):
                raise ValueError(
                    f"Manba va output kesishadi: {source} <-> {root}. "
                    "Natijalar alohida papkaga yozilishi shart."
                )
        return self

    @property
    def ffmpeg_dir(self) -> Path:
        """Pinned FFmpeg binarlari papkasi."""
        if self.tools_dir is not None:
            return self.tools_dir
        return self.project_root / "tools" / "ffmpeg" / "bin"

    @property
    def ffmpeg_exe(self) -> Path:
        return self.ffmpeg_dir / "ffmpeg.exe"

    @property
    def ffprobe_exe(self) -> Path:
        return self.ffmpeg_dir / "ffprobe.exe"

    @property
    def configs_dir(self) -> Path:
        return self.project_root / "configs"


def _read_yaml(path: Path) -> dict[str, Any]:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Konfiguratsiya faylini o'qib bo'lmadi: {path}", hint=str(exc)) from exc
    try:
        data = yaml.safe_load(raw) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML sintaksis xatosi: {path}", hint=str(exc)) from exc
    if not isinstance(data, dict):
        raise ConfigError(f"YAML ildizi obyekt (mapping) bo'lishi kerak: {path}")
    return data


def load_config(path: Path | None = None, *, overrides: dict[str, Any] | None = None) -> AppConfig:
    """Konfiguratsiyani yuklaydi: default → YAML → aniq override'lar."""
    data: dict[str, Any] = {}
    if path is not None:
        data = _read_yaml(path)
    if overrides:
        data = {**data, **overrides}
    try:
        return AppConfig.model_validate(data)
    except Exception as exc:  # pydantic ValidationError
        raise ConfigError(
            "Konfiguratsiya validatsiyadan o'tmadi",
            hint=str(exc),
        ) from exc
