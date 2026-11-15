"""Read-only Ingest index builder from an existing FFprobe inventory.

This stage never probes or hashes source contents. It validates paths and file
metadata using stat(), then writes a derived index only through SafeWriter.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .errors import AccessDeniedError, ConfigError, MediaError
from .paths import normalize_path, validate_relative
from .policy import PathRole, ProtectionPolicy
from .safe_io import SafeWriter

__all__ = ["build_media_index"]

REPORT_TYPE = "READ_ONLY_MEDIA_TECHNICAL_INVENTORY"
INDEX_SCHEMA = "wedding-media-index/1"
SUPPORTED_EXTENSIONS = frozenset(
    {
        ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts",
        ".wav", ".mp3", ".aac", ".m4a", ".jpg", ".jpeg", ".png",
        ".tif", ".tiff", ".heic",
    }
)


def _relative_parts(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, str) or not raw.strip():
        raise MediaError("Inventar faylida source_relative_path bo'sh yoki noto'g'ri.")
    try:
        # FFprobe inventories are commonly produced on Windows; normalize both
        # separator styles before Path parses the relative components.
        return validate_relative(raw.replace("\\\\", "/"))
    except (OSError, ValueError) as exc:
        raise AccessDeniedError(f"Xavfli nisbiy media yo'li rad etildi: {raw!r}") from exc


def _stream_summary(streams: Any) -> list[dict[str, Any]]:
    if not isinstance(streams, list):
        raise MediaError("Inventar faylidagi streams ro'yxati noto'g'ri.")
    result: list[dict[str, Any]] = []
    for stream in streams:
        if not isinstance(stream, dict):
            raise MediaError("Inventar ichida noto'g'ri stream yozuvi bor.")
        result.append(
            {
                key: stream[key]
                for key in (
                    "index", "codec_type", "codec_name", "width", "height",
                    "pix_fmt", "r_frame_rate", "avg_frame_rate", "sample_rate",
                    "channels", "channel_layout", "duration", "duration_ts",
                    "time_base", "start_time", "start_pts",
                )
                if key in stream
            }
        )
    return result


def build_media_index(
    inventory_path: Path,
    policy: ProtectionPolicy,
) -> dict[str, Any]:
    """Validate an existing FFprobe report and return a stable metadata index.

    Source contents are not read: only file-system metadata (is_file/stat) is
    checked. SHA-256 is intentionally not generated in this lightweight stage.
    """
    report_path = normalize_path(inventory_path)
    if policy.role_of(report_path) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise AccessDeniedError(
            f"Inventar fayliga ruxsat yo'q: {inventory_path}",
            hint="Inventar source_roots yoki output_root ichida bo'lishi kerak.",
        )
    try:
        report = json.loads(report_path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ConfigError(f"Inventar faylini o'qib bo'lmadi: {report_path}", hint=str(exc)) from exc
    except json.JSONDecodeError as exc:
        raise MediaError(f"Inventar JSON buzilgan: {report_path}", hint=str(exc)) from exc

    if not isinstance(report, dict) or report.get("report_type") != REPORT_TYPE:
        raise MediaError("Noto'g'ri inventar turi. FFprobe texnik inventari talab qilinadi.")
    raw_root = report.get("source_root")
    if not isinstance(raw_root, str):
        raise MediaError("Inventarda source_root ko'rsatilmagan.")
    source_root = normalize_path(raw_root)
    if source_root not in policy.sources:
        raise AccessDeniedError(
            f"Inventar manbasi konfiguratsiyadagi source_roots bilan mos emas: {raw_root}"
        )
    raw_files = report.get("files")
    if not isinstance(raw_files, list):
        raise MediaError("Inventarda files ro'yxati yo'q yoki noto'g'ri.")

    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    unsupported: list[str] = []
    for entry in raw_files:
        if not isinstance(entry, dict):
            raise MediaError("Inventar ichida noto'g'ri fayl yozuvi bor.")
        parts = _relative_parts(entry.get("source_relative_path"))
        relative = Path(*parts)
        key = relative.as_posix().casefold()
        if key in seen:
            raise MediaError(f"Takroriy media yo'li topildi: {relative}")
        seen.add(key)
        target = normalize_path(source_root.joinpath(*parts))
        if policy.role_of(target) is not PathRole.SOURCE or not target.is_file():
            raise AccessDeniedError(
                "Media fayli source root ichida mavjud emas yoki tashqariga "
                f"yo'naltirilgan: {relative}"
            )
        if relative.suffix.casefold() not in SUPPORTED_EXTENSIONS:
            unsupported.append(relative.as_posix())
            continue
        try:
            stat = target.stat()
        except OSError as exc:
            raise MediaError(
                f"Media fayl metama'lumotini o'qib bo'lmadi: {relative}",
                hint=str(exc),
            ) from exc

        fmt = entry.get("format")
        if not isinstance(fmt, dict):
            raise MediaError(f"Format metama'lumoti yo'q: {relative}")
        raw_filename = fmt.get("filename")
        if isinstance(raw_filename, str) and normalize_path(raw_filename) != target:
            raise AccessDeniedError(
                f"Inventardagi fayl yo'li manba fayliga mos emas: {relative}"
            )
        try:
            reported_size = int(fmt["size"])
        except (KeyError, TypeError, ValueError) as exc:
            raise MediaError(f"Inventarda fayl hajmi noto'g'ri: {relative}") from exc
        if stat.st_size != reported_size:
            raise MediaError(
                f"Inventar eskirgan: fayl hajmi o'zgargan ({relative})",
                hint="FFprobe inventarini qayta olish kerak. Hozircha index yozilmadi.",
            )

        streams = _stream_summary(entry.get("streams", []))
        identity = hashlib.sha256(relative.as_posix().casefold().encode("utf-8")).hexdigest()[:20]
        records.append(
            {
                "id": identity,
                "relative_path": relative.as_posix(),
                "extension": relative.suffix.casefold(),
                "size_bytes": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "duration_seconds": fmt.get("duration"),
                "format_name": fmt.get("format_name"),
                "bit_rate": fmt.get("bit_rate"),
                "streams": streams,
                "sha256": None,
                "integrity": "metadata_only_not_hashed",
            }
        )

    records.sort(key=lambda item: item["relative_path"].casefold())
    if report.get("files_found") != len(raw_files):
        raise MediaError("Inventardagi files_found soni files ro'yxati bilan mos emas.")
    return {
        "schema": INDEX_SCHEMA,
        "source_root": str(source_root),
        "inventory_report": str(report_path),
        "inventory_created_local": report.get("created_local"),
        "index_mode": "read_only_metadata",
        "content_hashes_generated": False,
        "files_indexed": len(records),
        "unsupported_files": sorted(unsupported, key=str.casefold),
        "files": records,
    }


def write_media_index(
    inventory_path: Path,
    policy: ProtectionPolicy,
    writer: SafeWriter,
) -> dict[str, Any]:
    """Build and safely publish the index below the caller's output run root."""
    payload = build_media_index(inventory_path, policy)
    writer.write_json("media_index.json", payload)
    return payload


