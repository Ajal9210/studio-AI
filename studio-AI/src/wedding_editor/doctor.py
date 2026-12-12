"""Muhit diagnostikasi (``wedding-editor doctor``).

Hech narsa yozmaydi va hech narsani o'zgartirmaydi — faqat tekshiradi.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .core.config import AppConfig
from .core.errors import ConfigError, ToolIntegrityError, WriteDeniedError
from .core.pinned_tools import PinnedTools, load_pinned_tools
from .core.policy import build_policy
from .core.runtime_guard import run_tool
from .render.capabilities import probe_machine, recommend_execution

__all__ = ["Check", "Status", "run_doctor"]

Status = Literal["ok", "warn", "fail"]

_REQUIRED_MODULES: tuple[str, ...] = (
    "numpy",
    "scipy",
    "cv2",
    "scenedetect",
    "librosa",
    "numba",
    "pydantic",
    "lxml",
    "PIL",
    "imagehash",
    "soundfile",
    "typer",
    "rich",
    "yaml",
)

_MIN_FREE_GB = 20.0


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str
    hint: str | None = None


_SUPPORTED_PYTHON_VERSIONS: frozenset[tuple[int, int]] = frozenset({(3, 12), (3, 13)})


def _check_python() -> Check:
    version = sys.version_info
    if (version[0], version[1]) in _SUPPORTED_PYTHON_VERSIONS:
        return Check("Python", "ok", f"{version[0]}.{version[1]}.{version[2]}")
    return Check(
        "Python",
        "fail",
        f"{version[0]}.{version[1]}.{version[2]} (3.12 yoki 3.13 kerak)",
        hint="Loyiha papkasida `.venv\\Scripts\\python.exe` dan foydalaning.",
    )


def _probe_binary(
    path: Path,
    label: str,
    *,
    pinned: PinnedTools | None = None,
) -> Check:
    if not path.is_file():
        return Check(
            label,
            "fail",
            f"topilmadi: {path}",
            hint="tools papkasiga pinned ffmpeg/ffprobe qo'ying.",
        )
    try:
        verified_tools = pinned if pinned is not None else load_pinned_tools(path.parent)
        result = run_tool(
            path,
            ["-version"],
            tools_dir=path.parent,
            pinned=verified_tools,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError, ToolIntegrityError, WriteDeniedError) as exc:
        return Check(label, "fail", f"ishga tushmadi: {exc}")
    if result.returncode != 0:
        return Check(label, "fail", f"exit code {result.returncode}")
    first_line = (result.stdout or "").splitlines()[0] if result.stdout else "?"
    return Check(label, "ok", first_line.strip())


def _check_pinned(cfg: AppConfig) -> Check:
    """VERSION.lock va unda e'lon qilingan barcha binarlarni tekshiradi."""
    try:
        pinned = load_pinned_tools(cfg.ffmpeg_dir)
        pinned.verify()
    except (OSError, ToolIntegrityError) as exc:
        return Check("Pinned tools", "fail", str(exc))
    names = ", ".join(sorted(pinned.names))
    return Check("Pinned tools", "ok", f"{pinned.version}: {names}")

def _check_modules() -> Check:
    missing = [m for m in _REQUIRED_MODULES if importlib.util.find_spec(m) is None]
    if missing:
        return Check(
            "Kutubxonalar",
            "fail",
            f"yo'q: {', '.join(missing)}",
            hint="`uv sync` yoki `uv pip install -e .` ni ishga tushiring.",
        )
    return Check("Kutubxonalar", "ok", f"{len(_REQUIRED_MODULES)} ta modul topildi")


def _check_tkinter() -> Check:
    """GUI (tkinter) uchun Tcl/Tk mavjudligini tekshiradi — oyna ochmaydi."""
    try:
        import tkinter
    except ImportError as exc:
        return Check(
            "Tkinter",
            "fail",
            f"import qilib bo'lmadi: {exc}",
            hint=(
                "GUI tkinter'da yozilgan. Windows'da Python'ni "
                '"tcl/tk and IDLE" komponenti bilan qayta o\'rnating '
                "yoki tizim Python'ida tkinter borligini tekshiring."
            ),
        )
    try:
        tcl = tkinter.Tcl()
        patchlevel = tcl.eval("info patchlevel")
    except tkinter.TclError as exc:
        return Check(
            "Tkinter",
            "fail",
            f"Tcl ishga tushmadi: {exc}",
            hint="Tcl/Tk kutubxonalari topilmadi yoki shikastlangan; Python'ni qayta o'rnating.",
        )
    return Check("Tkinter", "ok", f"tkinter {tkinter.TkVersion:g} (Tcl {patchlevel})")


def _check_disk(cfg: AppConfig) -> Check:
    target = cfg.project_root
    try:
        usage = shutil.disk_usage(target)
    except OSError as exc:
        return Check("Disk", "fail", f"aniqlab bo'lmadi: {exc}")
    free_gb = usage.free / (1024**3)
    detail = f"{free_gb:.1f} GB bo'sh ({target.drive or target})"
    if free_gb < _MIN_FREE_GB:
        return Check("Disk", "warn", detail, hint=f"Kamida {_MIN_FREE_GB} GB tavsiya etiladi.")
    return Check("Disk", "ok", detail)


def _find_premiere() -> Path | None:
    """Premiere Pro o'rnatilgan versiyalarini topadi (2023 afzal)."""
    roots = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Adobe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Adobe",
    ]
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        found.extend(p for p in root.glob("Adobe Premiere Pro*") if p.is_dir())
    if not found:
        return None
    # 2023 ni afzal ko'ramiz (Windows 10 21H2 bilan tasdiqlangan)
    found.sort(key=lambda p: ("2023" not in p.name, p.name))
    return found[0]


def _check_premiere() -> Check:
    path = _find_premiere()
    if path is None:
        return Check(
            "Premiere Pro",
            "warn",
            "topilmadi",
            hint="XML import faqat Premiere'da tekshiriladi. Dastur baribir ishlaydi.",
        )
    return Check("Premiere Pro", "ok", f"{path.name}  ({path})")


def _check_output_root(cfg: AppConfig) -> Check:
    root = cfg.output_root
    if root is None:
        return Check(
            "Output ildizi",
            "warn",
            "sozlanmagan (runtime'da beriladi)",
            hint="Har bir ishga tushirishda timestamped papka yaratiladi.",
        )
    if not root.exists():
        return Check("Output ildizi", "warn", f"mavjud emas: {root}")
    if not os.access(root, os.W_OK):
        return Check("Output ildizi", "fail", f"yozish huquqi yo'q: {root}")
    return Check("Output ildizi", "ok", str(root))


def _check_policy(cfg: AppConfig) -> Check:
    """Manba/output rollari to'g'ri ajratilganmi (STRICT DATA PROTECTION)."""
    if cfg.output_root is None:
        return Check(
            "Himoya siyosati",
            "warn",
            "output ildizi sozlanmagan",
            hint="`output_root` ko'rsatilmasa himoya siyosati qurilmaydi.",
        )
    if not cfg.source_roots:
        return Check(
            "Himoya siyosati",
            "warn",
            "manba ildizlari ko'rsatilmagan",
            hint="`source_roots` ga to'y materiali papkalarini qo'shing.",
        )

    tools = cfg.ffmpeg_dir if cfg.ffmpeg_dir.is_dir() else None
    try:
        policy = build_policy(
            sources=cfg.source_roots,
            output_root=cfg.output_root,
            tools_dir=tools,
        )
    except ConfigError as exc:
        return Check("Himoya siyosati", "fail", exc.message, hint=exc.hint)

    return Check(
        "Himoya siyosati",
        "ok",
        f"{len(policy.sources)} manba, id={policy.policy_id}",
    )


def _check_render_capabilities(cfg: AppConfig) -> Check:
    """Lokal apparat va render yo'lini maslahat sifatida baholaydi."""
    ffmpeg_path = cfg.ffmpeg_exe if cfg.ffmpeg_exe.is_file() else None
    try:
        caps = probe_machine(output_root=cfg.output_root, ffmpeg_path=ffmpeg_path)
        rec = recommend_execution("wedding_cinematic", caps)
    except Exception as exc:
        return Check("Render imkoniyatlari", "warn", f"aniqlab bo'lmadi: {exc}")
    gpu_names = ", ".join(gpu.name for gpu in caps.gpus) if caps.gpus else "aniqlanmadi"
    encoder = rec.preferred_video_encoder or "yo'q"
    detail = (
        f"CPU {caps.cpu_logical_cores} yadro | GPU: {gpu_names} | "
        f"Tavsiya: {rec.preferred_render_path} ({encoder})"
    )
    hint = ", ".join(rec.warnings) if rec.warnings else None
    status: Status = "warn" if rec.preferred_render_path == "unavailable" else "ok"
    return Check("Render imkoniyatlari", status, detail, hint=hint)


def run_doctor(cfg: AppConfig) -> list[Check]:
    """Barcha tekshiruvlarni bajaradi va natijalar ro'yxatini qaytaradi."""
    return [
        Check("OS", "ok", f"{platform.system()} {platform.release()}"),
        _check_python(),
        _check_pinned(cfg),
        _probe_binary(cfg.ffmpeg_exe, "FFmpeg"),
        _probe_binary(cfg.ffprobe_exe, "FFprobe"),
        _check_modules(),
        _check_tkinter(),
        _check_disk(cfg),
        _check_premiere(),
        _check_render_capabilities(cfg),
        _check_policy(cfg),
        _check_output_root(cfg),
    ]


def has_failures(checks: list[Check]) -> bool:
    return any(c.status == "fail" for c in checks)
