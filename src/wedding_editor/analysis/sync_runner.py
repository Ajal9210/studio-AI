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

from .audio_sync import estimate_audio_offset
from .media_model import build_media_file
from .multicam_sync import estimate_multicam_sync
from .source_paths import resolve_index_record_path


def _camera_name(record: dict[str, Any]) -> str:
    relative = str(record.get("relative_path", "")).replace("\\", "/")
    parts = relative.split("/")
    if len(parts) > 1:
        return parts[-2]
    root = record.get("source_root")
    if isinstance(root, str) and root.strip():
        return Path(root).name or "unknown"
    return "unknown"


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
    camera_clip_counts: dict[str, int] = {}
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
        camera_clip_counts[camera] = camera_clip_counts.get(camera, 0) + 1
        previous = candidates.get(camera)
        if previous is None or media.duration_frames > previous[0]:
            candidates[camera] = (media.duration_frames, record)

    camera_names = sorted(candidates)
    multi_clip_cameras = {
        camera: count for camera, count in camera_clip_counts.items() if count > 1
    }
    if len(camera_names) >= 2 and multi_clip_cameras:
        report = {
            "schema": "ai-editor-audio-sync/1",
            "status": "review_required",
            "reason": (
                "Har bir kamera papkasida bir nechta audio klip bor. "
                "Kliplararo vaqt xaritasi aniqlanmaguncha faqat eng uzun klipni "
                "tanlab sinxronlash xavfsiz emas."
            ),
            "camera_count": len(camera_names),
            "camera_clip_counts": camera_clip_counts,
            "pairs": [],
            "sync_mode": "multi_clip_requires_clip_aware_sync",
            "source_policy": "read_only",
            "automatic_timeline_alignment": False,
        }
        writer.write_json("sync_report.json", report)
        return report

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
        source_path = resolve_index_record_path(record, source_root=source, policy=policy)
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
    sequence_fps = config.export.sequence_fps_num / config.export.sequence_fps_den
    audio_by_camera = {camera: decoded[camera][0] for camera in camera_names}
    use_windowed_multicam = len(camera_names) <= 4 and all(
        samples.size >= config.sync.sample_rate * 4 for samples in audio_by_camera.values()
    )
    pairs: list[dict[str, Any]] = []

    if use_windowed_multicam:
        multicam_report = estimate_multicam_sync(
            audio_by_camera,
            sample_rate=config.sync.sample_rate,
            sequence_fps=sequence_fps,
            window_seconds=config.sync.drift_window_s,
            step_seconds=config.sync.drift_step_s,
            max_initial_offset_seconds=config.sync.coarse_window_s,
            max_local_adjustment_seconds=config.sync.fine_window_s,
            min_confidence_db=config.sync.min_confidence_db,
        )
        for camera_result in multicam_report.cameras:
            segments = [
                {
                    "reference_start_seconds": segment.reference_start_seconds,
                    "offset_seconds": segment.offset_seconds,
                    "offset_frames": segment.offset_frames,
                    "confidence_db": segment.confidence_db,
                    "status": segment.status,
                }
                for segment in camera_result.segments
            ]
            uncertain_segments = [segment for segment in segments if segment["status"] != "ok"]
            review_reasons = []
            if camera_result.status != "ok":
                review_reasons.append("low_confidence_alignment")
            if camera_result.drift_status == "review_required":
                review_reasons.append("drift_out_of_bounds")
                if not uncertain_segments:
                    uncertain_segments = segments
            pairs.append(
                {
                    "camera_a": reference_camera,
                    "camera_b": camera_result.camera_id,
                    "offset_frames": camera_result.offset_frames,
                    "offset_seconds": camera_result.offset_seconds,
                    "confidence_db": camera_result.confidence_db,
                    "method": "windowed_fft_envelope",
                    "status": camera_result.status,
                    "needs_manual_review": camera_result.status != "ok",
                    "drift_ppm": camera_result.drift_ppm,
                    "drift_status": camera_result.drift_status,
                    "segments": segments,
                    "uncertain_segments": uncertain_segments,
                    "review_reasons": review_reasons,
                }
            )
    else:
        for camera in camera_names[1:]:
            candidate_audio, _ = decoded[camera]
            estimate = estimate_audio_offset(
                reference_camera,
                camera,
                decoded[reference_camera][0],
                candidate_audio,
                sample_rate=config.sync.sample_rate,
                sequence_fps=sequence_fps,
                max_offset_seconds=config.sync.coarse_window_s,
                min_confidence_db=config.sync.min_confidence_db,
            )
            pairs.append(
                {
                    "camera_a": estimate.camera_a,
                    "camera_b": estimate.camera_b,
                    "offset_frames": estimate.offset_frames,
                    "offset_seconds": estimate.offset_frames / sequence_fps,
                    "confidence_db": estimate.confidence_db,
                    "method": estimate.method,
                    "status": estimate.status,
                    "needs_manual_review": estimate.needs_manual_review,
                    "drift_ppm": None,
                    "drift_status": "insufficient_windows",
                    "segments": [],
                    "uncertain_segments": [],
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
        "automatic_timeline_alignment": bool(all_ok and use_windowed_multicam),
        "sync_mode": "windowed_multicam" if use_windowed_multicam else "pairwise_fallback",
        "drift_window_seconds": config.sync.drift_window_s,
        "drift_step_seconds": config.sync.drift_step_s,
        "source_files": {
            camera: str(candidates[camera][1]["relative_path"]) for camera in camera_names
        },
    }
    writer.write_json("sync_report.json", report)
    return report
