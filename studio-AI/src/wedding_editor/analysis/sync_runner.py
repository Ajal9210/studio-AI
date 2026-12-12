"""Protected FFmpeg audio extraction and camera-pair synchronization."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import soundfile as sf  # type: ignore[import-untyped]

from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.pinned_tools import load_pinned_tools
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.runtime_guard import run_tool
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader

from .audio_sync import estimate_audio_offset, estimate_piecewise_drift_sync
from .media_model import build_media_file


def _camera_name(record: dict[str, Any]) -> str:
    relative = str(record.get("relative_path", "")).replace("\\", "/")
    parts = relative.split("/")
    return parts[-2] if len(parts) > 1 else "unknown"


def run_audio_sync(
    records: list[dict[str, Any]],
    *,
    source_root: Path,
    config: AppConfig,
    policy: ProtectionPolicy,
    writer: SafeWriter,
) -> dict[str, Any]:
    """Synchronize one representative audio recording per camera folder.

    Source files are opened read-only by FFmpeg and SHA-256 checked immediately
    before and after extraction. The extracted WAVs are output artifacts.
    """
    if policy.role_of(writer.root) is not PathRole.OUTPUT:
        raise MediaError("Audio sync output papkasi OUTPUT sifatida tasdiqlanmagan.")
    source = source_root.resolve(strict=True)
    if policy.role_of(source) is not PathRole.SOURCE:
        raise MediaError("Audio sync source_root SOURCE sifatida tasdiqlanmagan.")

    candidates: dict[str, tuple[int, dict[str, Any]]] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        streams = record.get("streams", [])
        if not isinstance(streams, list) or not any(
            isinstance(stream, dict) and stream.get("codec_type") == "audio" for stream in streams
        ):
            continue
        try:
            media = build_media_file(record)
        except MediaError:
            continue
        camera = _camera_name(record)
        previous = candidates.get(camera)
        if previous is None or media.duration_frames > previous[0]:
            candidates[camera] = (media.duration_frames, record)

    camera_names = sorted(candidates)
    if len(camera_names) < 2:
        report = {
            "schema": "ai-editor-audio-sync/1",
            "status": "not_applicable",
            "reason": "Kamida ikkita audio yozuvi mavjud kamera kerak.",
            "camera_count": len(camera_names),
            "pairs": [],
            "source_policy": "read_only",
        }
        writer.write_json("sync_report.json", report)
        return report

    writer.ensure_dir("sync_audio")
    pinned = load_pinned_tools(config.ffmpeg_dir)
    pinned.verify()
    reader = SourceReader(policy)
    decoded: dict[str, tuple[Any, int]] = {}

    for camera in camera_names:
        record = candidates[camera][1]
        media = build_media_file(record)
        source_path = (source / media.path).resolve(strict=True)
        if policy.role_of(source_path) is not PathRole.SOURCE or not source_path.is_file():
            raise MediaError(f"Audio sync manba yo'li SOURCE emas: {media.path}")
        before = reader.check(source_path)
        wav_path = writer.path(f"sync_audio/{media.id}.wav")
        result = run_tool(
            config.ffmpeg_exe,
            [
                "-i",
                str(source_path),
                "-vn",
                "-map",
                "0:a:0",
                "-ac",
                "1",
                "-ar",
                str(config.sync.sample_rate),
                "-c:a",
                "pcm_s16le",
                "-f",
                "wav",
                str(wav_path),
            ],
            tools_dir=config.ffmpeg_dir,
            policy=policy,
            input_paths=(source_path,),
            output_path=wav_path,
            pinned=pinned,
            timeout=max(300.0, media.duration_frames / media.fps * 2.0),
        )
        if result.returncode != 0 or not wav_path.is_file():
            raise MediaError(
                f"Audio ajratib olinmadi: {media.path}",
                hint=(result.stderr or result.stdout)[-2000:],
            )
        after = reader.check(source_path)
        if (
            before.sha256 != after.sha256
            or before.size != after.size
            or before.mtime_ns != after.mtime_ns
        ):
            raise MediaError(f"Audio extraction vaqtida manba o'zgardi: {media.path}")
        samples, rate = sf.read(wav_path, dtype="float32", always_2d=False)
        if rate != config.sync.sample_rate:
            raise MediaError(f"Audio sample rate kutilmagan: {rate}")
        decoded[camera] = (samples, rate)

    reference_camera = camera_names[0]
    reference_audio, _ = decoded[reference_camera]
    seq_fps = config.export.sequence_fps_num / config.export.sequence_fps_den
    pairs: list[dict[str, Any]] = []
    for camera in camera_names[1:]:
        candidate_audio, _ = decoded[camera]
        estimate = estimate_audio_offset(
            reference_camera,
            camera,
            reference_audio,
            candidate_audio,
            sample_rate=config.sync.sample_rate,
            sequence_fps=seq_fps,
            max_offset_seconds=config.sync.coarse_window_s,
            min_confidence_db=config.sync.min_confidence_db,
        )
        drift_info: dict[str, Any] = {
            "drift_ppm": 0.0,
            "drift_seconds_per_minute": 0.0,
            "segments": [],
            "unresolved_ranges": [],
        }
        if min(len(reference_audio), len(candidate_audio)) >= config.sync.sample_rate * 4:
            try:
                drift = estimate_piecewise_drift_sync(
                    reference_camera,
                    camera,
                    reference_audio,
                    candidate_audio,
                    sample_rate=config.sync.sample_rate,
                    sequence_fps=seq_fps,
                    max_offset_seconds=min(60.0, config.sync.coarse_window_s),
                    min_confidence_db=config.sync.min_confidence_db,
                )
                drift_info = {
                    "drift_ppm": drift.drift_ppm,
                    "drift_seconds_per_minute": drift.drift_seconds_per_minute,
                    "segments": [item.model_dump(mode="json") for item in drift.segments],
                    "unresolved_ranges": [list(rng) for rng in drift.unresolved_ranges],
                }
            except MediaError:
                pass
        pairs.append(
            {
                "camera_a": estimate.camera_a,
                "camera_b": estimate.camera_b,
                "offset_frames": estimate.offset_frames,
                "offset_seconds": estimate.offset_frames
                * config.export.sequence_fps_den
                / config.export.sequence_fps_num,
                "confidence_db": estimate.confidence_db,
                "method": estimate.method,
                "status": estimate.status,
                "needs_manual_review": estimate.needs_manual_review,
                **drift_info,
            }
        )

    all_ok = bool(pairs) and all(pair["status"] == "ok" for pair in pairs)
    report = {
        "schema": "ai-editor-audio-sync/1",
        "status": "synchronized" if all_ok else "review_required",
        "reference_camera": reference_camera,
        "camera_count": len(camera_names),
        "pairs": pairs,
        "sample_rate": config.sync.sample_rate,
        "sequence_fps": {
            "numerator": config.export.sequence_fps_num,
            "denominator": config.export.sequence_fps_den,
        },
        "source_policy": "read_only",
        "extraction_method": "pinned_ffmpeg_pcm_wav",
        "automatic_timeline_alignment": False,
    }
    writer.write_json("sync_report.json", report)
    return report
