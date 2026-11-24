"""Media servisi: media indeksini o'qish, manbani aniqlash va preview pipeline.

Modul GUI oynasidan mustaqil — ``tkinter`` import qilmaydi va ``tk.Tk()``
yaratmaydi. Preview funksiyasi tashqi dependency'larni (tool runner, reader
factory, pinned loader) aniq qabul qiladi, shuning uchun uni oynasiz sinash
mumkin. Xavfsizlik qoidalari o'zgarmaydi: indeks faqat output ichidan
o'qiladi, manba esa faqat ``ProtectionPolicy`` ruxsat bergan ildizdan
aniqlanadi.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import subprocess
import tempfile
from uuid import uuid4
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .core.config import AppConfig
from .core.pinned_tools import PinnedTools
from .core.policy import PathRole, ProtectionPolicy
from .core.safe_io import FileDigest, SafeWriter
from .core.source_reader import SourceReader
from .render.presets import (
    RenderTarget,
    build_encoder_args,
    build_video_filter,
    get_render_preset,
    parse_ffprobe_payload,
    validate_render_probe,
)

__all__ = [
    "AUDIO_EXTENSIONS",
    "AUTO_VIDEO_EXTENSIONS",
    "PHOTO_EXTENSIONS",
    "VIDEO_EXTENSIONS",
    "_read_media_index",
    "_resolve_indexed_source",
    "build_video_choices",
    "count_video_records",
    "create_media_index",
    "render_single_clip_preview",
    "summarize_media_index",
]

VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".m4v", ".avi", ".mkv"})
AUTO_VIDEO_EXTENSIONS = frozenset(VIDEO_EXTENSIONS | {".mts", ".m2ts"})
PHOTO_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".heic"})
AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".m4a", ".aac", ".flac"})

ToolRunner = Callable[..., subprocess.CompletedProcess[str]]
ReaderFactory = Callable[[ProtectionPolicy], SourceReader]
PinnedLoader = Callable[[Path], PinnedTools]



def create_media_index(
    source_root: Path,
    index_path: Path,
    policy: ProtectionPolicy,
    *,
    config: AppConfig | None = None,
    runner: ToolRunner | None = None,
    pinned_loader: PinnedLoader | None = None,
    max_files: int = 100_000,
    selected_paths: set[Path] | None = None,
) -> dict[str, int]:
    """Build a metadata-only index, optionally restricted to exact selected files."""
    source = source_root.resolve(strict=True)
    if not source.is_dir() or policy.role_of(source) is not PathRole.SOURCE:
        raise ValueError("Tanlangan media papkasi ruxsat etilgan SOURCE ichida bo'lishi kerak.")
    target = index_path.resolve(strict=False)
    policy.assert_writable(target)
    if target.exists():
        raise FileExistsError("Media indeksi mavjud. Asl fayl ustiga yozilmadi.")

    pinned = None
    tools_dir: Path | None = None
    if config is not None:
        if runner is None or pinned_loader is None:
            raise ValueError("FFprobe metadata indexing requires the pinned tool runner.")
        tools_dir = config.ffmpeg_dir.resolve(strict=True)
        if policy.tools_dir != tools_dir:
            raise ValueError("FFprobe tools papkasi himoya siyosatidagi pinned papkaga mos emas.")
        pinned = pinned_loader(tools_dir)

    records: list[dict[str, object]] = []
    counts = {"videos": 0, "photos": 0, "audio": 0}
    extensions = AUTO_VIDEO_EXTENSIONS | PHOTO_EXTENSIONS | AUDIO_EXTENSIONS
    selected: set[Path] | None = None
    if selected_paths is not None:
        selected = set()
        for raw_path in selected_paths:
            candidate = Path(raw_path)
            if candidate.is_symlink():
                raise ValueError("Selected media paths must not be symbolic links.")
            resolved = candidate.resolve(strict=True)
            if not resolved.is_file() or not resolved.is_relative_to(source):
                raise ValueError("Selected media must be files inside the approved SOURCE root.")
            if policy.role_of(resolved) is not PathRole.SOURCE:
                raise ValueError("Selected media is outside the approved SOURCE policy.")
            if resolved.suffix.casefold() not in extensions:
                raise ValueError(f"Unsupported selected media type: {resolved.suffix}")
            selected.add(resolved)
        if not selected:
            raise ValueError("At least one selected media file is required.")
    for current, dirs, names in os.walk(source, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(
            name for name in dirs
            if not (current_path / name).is_symlink()
        )
        for name in sorted(names):
            candidate = current_path / name
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if selected is not None and candidate.resolve(strict=True) not in selected:
                continue
            extension = candidate.suffix.casefold()
            if extension not in extensions:
                continue
            try:
                stat = candidate.stat()
                relative = candidate.relative_to(source).as_posix()
            except OSError:
                continue

            format_data: dict[str, object] = {}
            streams: list[dict[str, object]] = []
            if config is not None and runner is not None and tools_dir is not None:
                probe_args = [
                    "-v", "error",
                    "-show_entries",
                    "format=filename,format_name,duration,size,bit_rate:"
                    "stream=index,codec_type,codec_name,width,height,pix_fmt,r_frame_rate,"
                    "avg_frame_rate,sample_rate,channels,channel_layout,duration,duration_ts,"
                    "time_base,start_time,start_pts",
                    "-of", "json",
                    str(candidate),
                ]
                probe = runner(
                    config.ffprobe_exe,
                    probe_args,
                    tools_dir=tools_dir,
                    policy=policy,
                    input_paths=[candidate],
                    pinned=pinned,
                    timeout=30.0,
                )
                if probe.returncode != 0:
                    raise RuntimeError(
                        f"FFprobe media metadata failed for {relative}: {probe.stderr[-500:]}"
                    )
                probe_payload = json.loads(probe.stdout)
                raw_format = probe_payload.get("format", {})
                raw_streams = probe_payload.get("streams", [])
                if not isinstance(raw_format, dict) or not isinstance(raw_streams, list):
                    raise ValueError(f"FFprobe metadata is malformed for {relative}.")
                format_data = raw_format
                streams = [item for item in raw_streams if isinstance(item, dict)]

            identity = hashlib.sha256(relative.casefold().encode("utf-8")).hexdigest()[:20]
            records.append({
                "id": identity,
                "relative_path": relative,
                "extension": extension,
                "size_bytes": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "duration_seconds": format_data.get("duration", 0),
                "format_name": format_data.get("format_name"),
                "bit_rate": format_data.get("bit_rate"),
                "streams": streams,
                "sha256": None,
                "integrity": "metadata_only_not_hashed",
            })
            if extension in AUTO_VIDEO_EXTENSIONS:
                counts["videos"] += 1
            elif extension in PHOTO_EXTENSIONS:
                counts["photos"] += 1
            else:
                counts["audio"] += 1
            if len(records) > max_files:
                raise ValueError(f"Media fayllari soni {max_files} chegaradan oshdi.")

    payload = {
        "schema": "wedding-media-index/1",
        "created_at": datetime.now().astimezone().isoformat(),
        "source_root": str(source),
        "index_mode": "ffprobe_metadata_only" if config is not None else "stat_only",
        "content_hashes_generated": False,
        "files": records,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    policy.assert_writable(target)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=target.parent,
            prefix=".media-index-", suffix=".tmp", delete=False,
        ) as handle:
            temporary_name = handle.name
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        if target.exists():
            raise FileExistsError("Media indeksi mavjud. Asl fayl ustiga yozilmadi.")
        os.replace(temporary_name, target)
        temporary_name = None
    finally:
        if temporary_name:
            with contextlib.suppress(OSError):
                os.unlink(temporary_name)
    if selected is not None and len(records) != len(selected):
        raise ValueError("One or more selected Premiere media files were not indexed.")
    return {**counts, "total": len(records)}


def _read_media_index(index_path: Path, policy: ProtectionPolicy) -> dict[str, object]:
    """Faqat output ichidagi media indeksining JSON metadata'sini o'qiydi."""
    resolved = index_path.resolve(strict=True)
    if policy.role_of(resolved) is not PathRole.OUTPUT:
        raise ValueError("Media indeksi faqat output papkasi ichidan tanlanishi mumkin.")
    if resolved.suffix.lower() != ".json" or not resolved.is_file():
        raise ValueError("JSON media_index.json faylini tanlang.")
    if resolved.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("Media indeksi hajmi ruxsat etilgan 50 MB chegaradan katta.")

    payload = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != "wedding-media-index/1":
        raise ValueError("Media indeksi sxemasi tanilmadi.")
    files = payload.get("files")
    if not isinstance(files, list) or not all(isinstance(item, dict) for item in files):
        raise ValueError("Media indeksidagi files ro'yxati noto'g'ri.")
    return payload


def _resolve_indexed_source(
    payload: dict[str, object],
    record: dict[str, object],
    policy: ProtectionPolicy,
) -> Path:
    """Indeks yozuvini faqat aniq manba ildizi ichidagi video faylga yechadi."""
    raw_root = payload.get("source_root")
    if not isinstance(raw_root, str) or not raw_root:
        raise ValueError("Indeksda source_root ko'rsatilmagan.")
    source_root = Path(raw_root).resolve(strict=True)
    if not any(source_root == allowed or source_root.is_relative_to(allowed) for allowed in policy.sources):
        raise ValueError("Indeks manba ildizi amaldagi himoya siyosatiga mos emas.")

    relative_value = record.get("relative_path")
    if not isinstance(relative_value, str) or not relative_value:
        raise ValueError("Klipning relative_path qiymati noto'g'ri.")
    relative = Path(relative_value)
    if relative.is_absolute() or any(part in {"..", ""} for part in relative.parts):
        raise ValueError("Klip yo'li manba papkasidan tashqariga chiqishga urinmoqda.")
    source = (source_root / relative).resolve(strict=True)
    if not source.is_relative_to(source_root) or policy.role_of(source) is not PathRole.SOURCE:
        raise ValueError("Klip yo'li ruxsat etilgan manba papkasi ichida emas.")
    if not source.is_file():
        raise ValueError("Tanlangan klip oddiy fayl emas.")
    extension = str(record.get("extension", "")).lower()
    if extension not in AUTO_VIDEO_EXTENSIONS:
        raise ValueError("Faqat video klip tanlash mumkin.")
    expected_size = record.get("size_bytes")
    if isinstance(expected_size, bool) or not isinstance(expected_size, int):
        raise ValueError("Indeksda klip hajmi ko'rsatilmagan.")
    if source.stat().st_size != expected_size:
        raise ValueError("Klip hajmi indeksdagi qiymatga mos emas. Sinov to'xtatildi.")
    return source


def summarize_media_index(index_path: Path, policy: ProtectionPolicy) -> dict[str, int | float]:
    """Output ichidagi indeks JSON'ini o'qiydi; media fayllariga tegmaydi."""
    payload = _read_media_index(index_path, policy)
    files = payload["files"]
    assert isinstance(files, list)

    counts = {"videos": 0, "photos": 0, "audio": 0}
    duration_seconds = 0.0
    for item in files:
        extension = str(item.get("extension", "")).lower()
        if extension in AUTO_VIDEO_EXTENSIONS:
            counts["videos"] += 1
            duration = item.get("duration_seconds", 0)
            if isinstance(duration, (int, float, str)) and not isinstance(duration, bool):
                try:
                    duration_value = float(duration)
                except ValueError:
                    duration_value = 0.0
                if math.isfinite(duration_value) and duration_value > 0:
                    duration_seconds += duration_value
        elif extension in PHOTO_EXTENSIONS:
            counts["photos"] += 1
        elif extension in AUDIO_EXTENSIONS:
            counts["audio"] += 1

    return {
        **counts,
        "total": len(files),
        "video_duration_seconds": round(duration_seconds, 2),
    }


def build_video_choices(files: list[object]) -> dict[str, dict[str, object]]:
    """Indeks yozuvlaridan GUI combobox uchun yorliq -> yozuv xaritasini quradi.

    Oyna yaratmaydi va fayllarga tegmaydi — faqat JSON metadata bilan ishlaydi.
    """
    choices: dict[str, dict[str, object]] = {}
    for item in files:
        if not isinstance(item, dict):
            continue
        if str(item.get("extension", "")).lower() not in AUTO_VIDEO_EXTENSIONS:
            continue
        relative = Path(str(item.get("relative_path", ""))).name
        try:
            seconds = float(item.get("duration_seconds", 0) or 0)
        except (TypeError, ValueError):
            seconds = 0.0
        label = f"{relative}  |  {seconds:.2f}s  |  {item.get('id', '')}"
        choices[label] = item
    return choices


def count_video_records(files: list[object]) -> int:
    """Indeksdagi video yozuvlar sonini qaytaradi (auto-montaj darvozasi)."""
    return sum(
        1
        for item in files
        if isinstance(item, dict)
        and str(item.get("extension", "")).casefold() in AUTO_VIDEO_EXTENSIONS
    )


def render_single_clip_preview(
    index_path: Path,
    media_id: str,
    config: AppConfig,
    policy: ProtectionPolicy,
    *,
    runner: ToolRunner,
    reader_factory: ReaderFactory,
    pinned_loader: PinnedLoader,
    max_duration_seconds: float = 60.0,
    preset_id: str = "h264_preview",
) -> Path:
    """Bitta tasdiqlangan manba klipidan preset asosida QC qilingan preview yaratadi."""
    preset = get_render_preset(preset_id)
    payload = _read_media_index(index_path, policy)
    files = payload["files"]
    assert isinstance(files, list)
    matches = [item for item in files if item.get("id") == media_id]
    if len(matches) != 1:
        raise ValueError("Indeksda tanlangan klip yagona ID bilan topilmadi.")
    record = matches[0]
    source = _resolve_indexed_source(payload, record, policy)

    tools_dir = config.ffmpeg_dir.resolve(strict=True)
    if policy.tools_dir != tools_dir:
        raise ValueError("FFmpeg tools papkasi himoya siyosatidagi pinned papkaga mos emas.")
    pinned = pinned_loader(tools_dir)
    reader = reader_factory(policy)
    before: FileDigest = reader.check(source)

    probe_args = [
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,width,height,avg_frame_rate",
        "-of",
        "json",
        str(source),
    ]
    probe = runner(
        config.ffprobe_exe,
        probe_args,
        tools_dir=tools_dir,
        policy=policy,
        input_paths=[source],
        pinned=pinned,
        timeout=30.0,
    )
    if probe.returncode != 0:
        raise RuntimeError(f"FFprobe xatosi: {probe.stderr[-2000:]}")
    probe_data = json.loads(probe.stdout)
    duration = float(probe_data.get("format", {}).get("duration", 0))
    if not math.isfinite(duration) or duration <= 0 or duration > max_duration_seconds:
        raise ValueError(f"Sinov klipi 0 dan {max_duration_seconds:g} soniyagacha bo'lishi kerak.")
    streams = probe_data.get("streams", [])
    video_streams = [item for item in streams if item.get("codec_type") == "video"]
    if not video_streams:
        raise ValueError("Klipda video oqimi topilmadi.")
    video = video_streams[0]
    width, height = int(video["width"]), int(video["height"])
    if width <= 0 or height <= 0 or width > 3840 or height > 2160:
        raise ValueError("Klip o'lchami qo'llab-quvvatlanmaydi (maksimum 4K).")

    fps_num = config.export.sequence_fps_num
    fps_den = config.export.sequence_fps_den
    target = RenderTarget(
        profile_id="single_clip_preview",
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
    )
    frame_count = round(duration * fps_num / fps_den)
    if frame_count < 1:
        raise ValueError("Klip davomiyligi bitta kadrdan ham qisqa.")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    writer = SafeWriter(policy.output_root / f"preview-{stamp}-{uuid4().hex[:8]}")
    writer.ensure_root(fresh=True)
    output = writer.path(f"WeddingAIEditor_preview_{preset.preset_id}.{preset.container}")
    policy.assert_writable(output)

    input_has_audio = any(
        item.get("codec_type") == "audio" for item in streams if isinstance(item, dict)
    )
    ffmpeg_args = [
        "-hide_banner",
        "-loglevel",
        "warning",
        "-n",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-vf",
        build_video_filter(target, aspect_policy=preset.aspect_policy),
        "-frames:v",
        str(frame_count),
        *build_encoder_args(preset),
        "-t",
        f"{duration:.6f}",
        "-metadata",
        "title=KARIMOV PRODUCTION AI Editor Preview",
        str(output),
    ]
    rendered = runner(
        config.ffmpeg_exe,
        ffmpeg_args,
        tools_dir=tools_dir,
        policy=policy,
        input_paths=[source],
        output_path=output,
        pinned=pinned,
        timeout=600.0,
    )
    if rendered.returncode != 0:
        raise RuntimeError(f"FFmpeg eksport xatosi: {rendered.stderr[-3000:]}")
    if not output.is_file() or output.stat().st_size <= 0:
        raise RuntimeError("FFmpeg natija faylini yaratmadi.")
    after: FileDigest = reader.check(source)
    if before != after:
        raise RuntimeError("Asl klip hash'i o'zgardi. Natija tekshiruvdan o'tmadi.")

    validation = runner(
        config.ffprobe_exe,
        [
            "-v",
            "error",
            "-count_frames",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate,"
            "nb_read_frames,pix_fmt,color_primaries,color_transfer,color_space,"
            "color_range,sample_rate,channels",
            "-of",
            "json",
            str(output),
        ],
        tools_dir=tools_dir,
        policy=policy,
        input_paths=[output],
        pinned=pinned,
        timeout=30.0,
    )
    if validation.returncode != 0:
        raise RuntimeError(f"MP4 tekshiruvi xatosi: {validation.stderr[-2000:]}")
    result_data = json.loads(validation.stdout)
    try:
        render_probe = parse_ffprobe_payload(result_data, container=preset.container)
    except ValueError as exc:
        if "no video stream" in str(exc):
            raise RuntimeError("Eksport qilingan MP4 ichida video oqimi topilmadi.") from exc
        raise RuntimeError(f"Eksport metadata tekshiruvi xatosi: {exc}") from exc
    qc = validate_render_probe(
        render_probe,
        preset,
        target,
        expected_duration_seconds=duration,
        audio_required=input_has_audio,
    )
    if not qc.passed:
        raise RuntimeError(
            "Eksport qilingan preview texnik tekshiruvdan o'tmadi (QC): " + ", ".join(qc.issues)
        )
    return output
