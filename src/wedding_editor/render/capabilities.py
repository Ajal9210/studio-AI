"""Read-only workstation capability probe and profile-aware render advice.

This module does not render, install software, upload media or change system
settings. Recommendations are advisory and never silently lower final quality.
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

_GIB = 1024**3
_ENCODER_PRIORITY = (
    "h264_nvenc",
    "hevc_nvenc",
    "h264_qsv",
    "hevc_qsv",
    "h264_amf",
    "hevc_amf",
    "libx264",
)
_PROFILE_WORKLOADS = {
    "wedding_cinematic": "heavy",
    "event_documentary": "heavy",
    "commercial_brand": "balanced",
    "product_showcase": "balanced",
    "social_reels": "light",
    "automotive_dynamic": "heavy",
    "motion_design": "heavy",
    "custom_flexible": "balanced",
}


class WorkloadClass(StrEnum):
    LIGHT = "light"
    BALANCED = "balanced"
    HEAVY = "heavy"


class GPUDevice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=160)
    vendor: Literal["nvidia", "amd", "intel", "unknown"] = "unknown"
    dedicated_memory_bytes: int | None = Field(default=None, ge=0)


class MachineCapabilities(BaseModel):
    """Snapshot of locally available compute/render capabilities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    platform: str = Field(min_length=1, max_length=80)
    cpu_logical_cores: int = Field(ge=1)
    ram_total_bytes: int = Field(ge=0)
    ram_available_bytes: int = Field(ge=0)
    output_disk_free_bytes: int = Field(ge=0)
    gpus: tuple[GPUDevice, ...] = ()
    ffmpeg_available: bool = False
    ffmpeg_encoders: tuple[str, ...] = ()
    hardware_encoder_runtime_verified: bool = False
    premiere_pro_found: bool = False
    media_encoder_found: bool = False


class ExecutionRecommendation(BaseModel):
    """Non-binding plan suggestion; final delivery quality is not altered."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    profile_id: str
    workload: WorkloadClass
    resource_tier: Literal["entry", "balanced", "high"]
    preferred_render_path: Literal["premiere_media_encoder", "ffmpeg_local", "unavailable"]
    preferred_video_encoder: str | None = None
    hardware_encoder_candidates: tuple[str, ...] = ()
    preview_proxy_recommended: bool = False
    cloud_required: Literal[False] = False
    final_quality_reduced: Literal[False] = False
    warnings: tuple[str, ...] = ()


def recommend_execution(
    profile_id: str, capabilities: MachineCapabilities
) -> ExecutionRecommendation:
    """Map profile intent and detected hardware to an advisory local strategy."""
    workload_value = _PROFILE_WORKLOADS.get(profile_id)
    warnings: list[str] = []
    if workload_value is None:
        workload = WorkloadClass.BALANCED
        warnings.append("unknown_profile_using_balanced_advisory")
    else:
        workload = WorkloadClass(workload_value)

    max_vram = max(
        (gpu.dedicated_memory_bytes or 0 for gpu in capabilities.gpus),
        default=0,
    )
    if capabilities.ram_total_bytes >= 32 * _GIB and (
        max_vram >= 8 * _GIB or capabilities.cpu_logical_cores >= 16
    ):
        resource_tier: Literal["entry", "balanced", "high"] = "high"
    elif capabilities.ram_total_bytes >= 16 * _GIB and (
        max_vram >= 4 * _GIB or capabilities.cpu_logical_cores >= 8
    ):
        resource_tier = "balanced"
    else:
        resource_tier = "entry"

    if capabilities.premiere_pro_found and capabilities.media_encoder_found:
        render_path: Literal["premiere_media_encoder", "ffmpeg_local", "unavailable"] = (
            "premiere_media_encoder"
        )
    else:
        # Studio AI prepares and verifies editable Premiere work. It must not
        # silently replace Premiere/Media Encoder delivery with a flattened
        # FFmpeg export when the Adobe export path is unavailable.
        render_path = "unavailable"
        warnings.append("premiere_media_encoder_not_detected")

    available_encoders = set(capabilities.ffmpeg_encoders)
    hardware_candidates = tuple(
        encoder
        for encoder in _ENCODER_PRIORITY
        if encoder != "libx264" and encoder in available_encoders
    )
    if capabilities.hardware_encoder_runtime_verified:
        preferred_encoder = next(
            (encoder for encoder in hardware_candidates),
            "libx264" if "libx264" in available_encoders else None,
        )
    else:
        preferred_encoder = "libx264" if "libx264" in available_encoders else None
    if hardware_candidates and not capabilities.hardware_encoder_runtime_verified:
        warnings.append("hardware_encoder_candidate_not_runtime_verified")
    if not capabilities.gpus:
        warnings.append("gpu_not_detected_or_vram_unavailable")
    if preferred_encoder is None:
        warnings.append("no_verified_video_encoder_candidate_detected")
    if capabilities.output_disk_free_bytes < 10 * _GIB:
        warnings.append("low_output_disk_space")
    if render_path == "unavailable":
        warnings.append("premiere_media_encoder_delivery_unavailable")

    proxy_recommended = capabilities.ram_total_bytes < 8 * _GIB or (
        workload is WorkloadClass.HEAVY and resource_tier == "entry"
    )
    if proxy_recommended:
        warnings.append("consider_explicit_preview_proxy_mode")

    return ExecutionRecommendation(
        profile_id=profile_id,
        workload=workload,
        resource_tier=resource_tier,
        preferred_render_path=render_path,
        preferred_video_encoder=preferred_encoder,
        hardware_encoder_candidates=hardware_candidates,
        preview_proxy_recommended=proxy_recommended,
        warnings=tuple(warnings),
    )


def probe_machine(
    *,
    output_root: Path | None = None,
    ffmpeg_path: Path | None = None,
) -> MachineCapabilities:
    """Read local hardware/software metadata only; never touches source media."""
    ram_total, ram_available = _memory_status()
    disk_target = output_root if output_root is not None else Path.home()
    while not disk_target.exists() and disk_target != disk_target.parent:
        disk_target = disk_target.parent
    if disk_target.is_file():
        disk_target = disk_target.parent
    disk_free = shutil.disk_usage(disk_target).free if disk_target.exists() else 0
    ffmpeg = _resolve_ffmpeg(ffmpeg_path)
    encoders = _probe_ffmpeg_encoders(ffmpeg) if ffmpeg is not None else ()
    premiere_found, media_encoder_found = _probe_adobe_installations()

    return MachineCapabilities(
        platform=os.name,
        cpu_logical_cores=max(1, os.cpu_count() or 1),
        ram_total_bytes=ram_total,
        ram_available_bytes=ram_available,
        output_disk_free_bytes=disk_free,
        gpus=_probe_gpus(),
        ffmpeg_available=ffmpeg is not None,
        ffmpeg_encoders=encoders,
        premiere_pro_found=premiere_found,
        media_encoder_found=media_encoder_found,
    )


def _memory_status() -> tuple[int, int]:
    if os.name == "nt":

        class MemoryStatusEx(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatusEx()
        status.dwLength = ctypes.sizeof(MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullTotalPhys), int(status.ullAvailPhys)
    return 0, 0


def _probe_gpus() -> tuple[GPUDevice, ...]:
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            result = subprocess.run(
                [
                    nvidia_smi,
                    "--query-gpu=name,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if result.returncode == 0:
                devices: list[GPUDevice] = []
                for line in result.stdout.splitlines():
                    parts = [part.strip() for part in line.split(",", maxsplit=1)]
                    if not parts or not parts[0]:
                        continue
                    memory = int(float(parts[1]) * 1024**2) if len(parts) > 1 else None
                    devices.append(
                        GPUDevice(
                            name=parts[0],
                            vendor="nvidia",
                            dedicated_memory_bytes=memory,
                        )
                    )
                if devices:
                    return tuple(devices)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass

    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return ()
    command = (
        "Get-CimInstance Win32_VideoController | "
        "ForEach-Object { '{0}|{1}' -f $_.Name,$_.AdapterRAM }"
    )
    try:
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    if result.returncode != 0:
        return ()

    devices = []
    for line in result.stdout.splitlines():
        name, separator, raw_memory = line.partition("|")
        if not name.strip():
            continue
        lowered = name.lower()
        vendor: Literal["nvidia", "amd", "intel", "unknown"] = "unknown"
        if "nvidia" in lowered or "geforce" in lowered or "quadro" in lowered:
            vendor = "nvidia"
        elif "amd" in lowered or "radeon" in lowered:
            vendor = "amd"
        elif "intel" in lowered or "uhd" in lowered or "iris" in lowered:
            vendor = "intel"
        try:
            memory_bytes = int(raw_memory) if separator and raw_memory.isdigit() else None
        except ValueError:
            memory_bytes = None
        devices.append(
            GPUDevice(
                name=name.strip(),
                vendor=vendor,
                dedicated_memory_bytes=memory_bytes,
            )
        )
    return tuple(devices)


def _resolve_ffmpeg(ffmpeg_path: Path | None) -> Path | None:
    if ffmpeg_path is not None:
        candidate = ffmpeg_path.expanduser()
        return candidate if candidate.is_file() else None
    located = shutil.which("ffmpeg")
    return Path(located) if located else None


def _probe_ffmpeg_encoders(ffmpeg: Path) -> tuple[str, ...]:
    try:
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ()
    if result.returncode != 0:
        return ()
    encoders = []
    for line in result.stdout.splitlines():
        match = re.match(r"^\s*[A-Z.]{6}\s+([A-Za-z0-9_]+)", line)
        if match:
            encoders.append(match.group(1))
    return tuple(sorted(set(encoders)))


def _probe_adobe_installations() -> tuple[bool, bool]:
    roots = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Adobe",
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Adobe",
    ]
    premiere_found = False
    media_encoder_found = False
    versions = ("2026", "2025", "2024", "2023", "2022")
    for root in roots:
        for version in versions:
            premiere_found |= (
                root / f"Adobe Premiere Pro {version}" / "Adobe Premiere Pro.exe"
            ).is_file()
            media_encoder_found |= (
                root / f"Adobe Media Encoder {version}" / "Adobe Media Encoder.exe"
            ).is_file()
    return premiere_found, media_encoder_found
