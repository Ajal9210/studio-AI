"""Protected per-file audio extraction and multicamera synchronization."""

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

from .audio_drift import estimate_audio_drift
from .audio_sync import estimate_audio_offset
from .media_model import build_media_file
from .multicam_sync_map import SyncEdge, resolve_sync_anchors
from .multicam_timeline import build_multicam_timeline_plan


def run_audio_sync(
    records: list[dict[str, Any]],
    *,
    source_root: Path,
    config: AppConfig,
    policy: ProtectionPolicy,
    writer: SafeWriter,
) -> dict[str, Any]:
    """Synchronize every audio-bearing media file using overlap measurements.

    Files are never assumed to be continuous merely because they share a camera
    folder. Every file receives an independent anchor through a connected graph
    of cross-camera audio matches. Disconnected or contradictory graphs require
    manual review and do not produce timeline placements.
    """
    if policy.role_of(writer.root) is not PathRole.OUTPUT:
        raise MediaError("Audio sync output papkasi OUTPUT sifatida tasdiqlanmagan.")
    source = source_root.resolve(strict=True)
    if policy.role_of(source) is not PathRole.SOURCE:
        raise MediaError("Audio sync source_root SOURCE sifatida tasdiqlanmagan.")

    media_records: dict[str, tuple[Any, dict[str, Any]]] = {}
    excluded_files: list[dict[str, Any]] = []
    for record in records:
        if not isinstance(record, dict):
            excluded_files.append({"media_id": None, "reason": "invalid_index_record"})
            continue
        streams = record.get("streams", [])
        if not isinstance(streams, list) or not any(
            isinstance(stream, dict) and stream.get("codec_type") == "audio"
            for stream in streams
        ):
            excluded_files.append(
                {
                    "media_id": record.get("id"),
                    "path": record.get("relative_path"),
                    "reason": "no_audio_stream_for_sync",
                }
            )
            continue
        try:
            media = build_media_file(record)
        except MediaError as exc:
            excluded_files.append(
                {
                    "media_id": record.get("id"),
                    "path": record.get("relative_path"),
                    "reason": "invalid_media_metadata",
                    "detail": str(exc),
                }
            )
            continue
        if media.id in media_records:
            raise MediaError(f"Takrorlangan media ID audio sync uchun mumkin emas: {media.id}")
        media_records[media.id] = (media, record)

    media_files = [entry[0] for entry in media_records.values()]
    camera_names = sorted({media.camera for media in media_files})
    if len(camera_names) < 2 or len(media_files) < 2:
        report = {
            "schema": "studio-ai-multicam-sync/2",
            "status": "not_applicable",
            "reason": "Kamida ikkita audio yozuvi mavjud kamera kerak.",
            "camera_count": len(camera_names),
            "file_count": len(media_files),
            "pairs": [],
            "files": [],
            "excluded_files": excluded_files,
            "source_policy": "read_only",
            "timeline_alignment_applied": False,
        }
        writer.write_json("sync_report.json", report)
        return report

    writer.ensure_dir("sync_audio")
    pinned = load_pinned_tools(config.ffmpeg_dir)
    pinned.verify()
    reader = SourceReader(policy)
    wav_paths: dict[str, Path] = {}

    for media in sorted(media_files, key=lambda item: (item.camera, item.path, item.id)):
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
        wav_paths[media.id] = wav_path

    ordered_media = sorted(media_files, key=lambda item: (item.camera, item.path, item.id))
    pair_reports: list[dict[str, Any]] = []
    accepted_edges: list[SyncEdge] = []
    for media_index, media_a in enumerate(ordered_media):
        samples_a, rate_a = sf.read(
            wav_paths[media_a.id],
            dtype="float32",
            always_2d=False,
        )
        if rate_a != config.sync.sample_rate:
            raise MediaError("Audio sample rate kutilmagan.")
        for media_b in ordered_media[media_index + 1 :]:
            samples_b, rate_b = sf.read(
                wav_paths[media_b.id],
                dtype="float32",
                always_2d=False,
            )
            if rate_a != config.sync.sample_rate or rate_b != config.sync.sample_rate:
                raise MediaError("Audio sample rate kutilmagan.")
            try:
                estimate = estimate_audio_offset(
                    media_a.id,
                    media_b.id,
                    samples_a,
                    samples_b,
                    sample_rate=config.sync.sample_rate,
                    sequence_fps=(
                        config.export.sequence_fps_num / config.export.sequence_fps_den
                    ),
                    max_offset_seconds=config.sync.coarse_window_s,
                    min_confidence_db=config.sync.min_confidence_db,
                )
                pair_status = estimate.status
                drift_report: dict[str, Any] = {
                    "status": "not_assessed",
                    "reason": "coarse_pair_low_confidence",
                }
                if pair_status == "ok":
                    drift = estimate_audio_drift(
                        media_a.id,
                        media_b.id,
                        samples_a,
                        samples_b,
                        sample_rate=config.sync.sample_rate,
                        initial_offset_seconds=estimate.offset_seconds,
                        sequence_fps=(
                            config.export.sequence_fps_num / config.export.sequence_fps_den
                        ),
                        min_confidence_db=config.sync.min_confidence_db,
                        window_seconds=config.sync.drift_window_s,
                        step_seconds=config.sync.drift_step_s,
                    )
                    drift_report = drift.to_dict()
                    if drift.status in ("drift_detected", "review_required", "insufficient_data"):
                        pair_status = "review_required"
                    else:
                        accepted_edges.append(
                            SyncEdge(
                                media_a=media_a.id,
                                media_b=media_b.id,
                                offset_frames=estimate.offset_frames,
                                confidence_db=estimate.confidence_db,
                                status="ok",
                                offset_seconds=estimate.offset_seconds,
                            )
                        )
                pair_reports.append(
                    {
                        "media_a": media_a.id,
                        "media_b": media_b.id,
                        "camera_a": media_a.camera,
                        "camera_b": media_b.camera,
                        "offset_frames": estimate.offset_frames,
                        "offset_seconds": estimate.offset_seconds,
                        "confidence_db": estimate.confidence_db,
                        "method": estimate.method,
                        "status": pair_status,
                        "needs_manual_review": pair_status != "ok",
                        "drift": drift_report,
                    }
                )
            except MediaError as exc:
                pair_reports.append(
                    {
                        "media_a": media_a.id,
                        "media_b": media_b.id,
                        "camera_a": media_a.camera,
                        "camera_b": media_b.camera,
                        "status": "failed",
                        "needs_manual_review": True,
                        "reason": str(exc),
                    }
                )

    reference_media_id = ordered_media[0].id
    drift_blockers = [
        pair for pair in pair_reports
        if isinstance(pair.get("drift"), dict)
        and pair["drift"].get("status") in (
            "drift_detected",
            "review_required",
            "insufficient_data",
        )
    ]
    if drift_blockers:
        report = {
            "schema": "studio-ai-multicam-sync/2",
            "status": "review_required",
            "reason": (
                "Variable audio-clock drift was detected, or reliable evidence was "
                "insufficient; constant-offset timeline placement is unsafe."
            ),
            "reference_media_id": reference_media_id,
            "camera_count": len(camera_names),
            "file_count": len(media_files),
            "pairs": pair_reports,
            "files": [],
            "excluded_files": excluded_files,
            "source_policy": "read_only",
            "extraction_method": "pinned_ffmpeg_pcm_wav",
            "timeline_plan_generated": False,
            "timeline_alignment_applied": False,
        }
        writer.write_json("sync_report.json", report)
        return report

    try:
        anchors = resolve_sync_anchors(
            [media.id for media in ordered_media],
            accepted_edges,
            reference_media_id=reference_media_id,
            min_confidence_db=config.sync.min_confidence_db,
            sequence_fps_num=config.export.sequence_fps_num,
            sequence_fps_den=config.export.sequence_fps_den,
        )
        if excluded_files:
            anchor_by_id = {anchor.media_id: anchor for anchor in anchors}
            report = {
                "schema": "studio-ai-multicam-sync/2",
                "status": "review_required",
                "reason": "Some indexed video files could not be safely synchronized.",
                "reference_media_id": reference_media_id,
                "camera_count": len(camera_names),
                "file_count": len(media_files),
                "pairs": pair_reports,
                "files": [
                    {
                        "media_id": media.id,
                        "path": media.path,
                        "camera": media.camera,
                        "offset_frames": anchor_by_id[media.id].offset_frames,
                        "offset_seconds": anchor_by_id[media.id].offset_seconds,
                        "confidence_db": anchor_by_id[media.id].confidence_db,
                        "placement_status": "not_exported_due_to_excluded_media",
                    }
                    for media in ordered_media
                ],
                "excluded_files": excluded_files,
                "source_policy": "read_only",
                "extraction_method": "pinned_ffmpeg_pcm_wav",
                "timeline_plan_generated": False,
                "timeline_alignment_applied": False,
            }
            writer.write_json("sync_report.json", report)
            return report
        plan = build_multicam_timeline_plan(
            media_files,
            anchors,
            sequence_fps_num=config.export.sequence_fps_num,
            sequence_fps_den=config.export.sequence_fps_den,
            min_confidence_db=config.sync.min_confidence_db,
        )
    except ValueError as exc:
        report = {
            "schema": "studio-ai-multicam-sync/2",
            "status": "review_required",
            "reason": str(exc),
            "reference_media_id": reference_media_id,
            "camera_count": len(camera_names),
            "file_count": len(media_files),
            "pairs": pair_reports,
            "files": [],
            "excluded_files": excluded_files,
            "source_policy": "read_only",
            "extraction_method": "pinned_ffmpeg_pcm_wav",
            "timeline_plan_generated": False,
            "timeline_alignment_applied": False,
        }
        writer.write_json("sync_report.json", report)
        return report

    anchor_by_id = {anchor.media_id: anchor for anchor in anchors}
    placement_by_id = {placement.media_id: placement for placement in plan.placements}
    file_reports = []
    for media in ordered_media:
        anchor = anchor_by_id[media.id]
        placement = placement_by_id.get(media.id)
        file_reports.append(
            {
                "media_id": media.id,
                "path": media.path,
                "camera": media.camera,
                "offset_frames": anchor.offset_frames,
                "offset_seconds": anchor.offset_seconds,
                "confidence_db": anchor.confidence_db,
                "track": placement.track if placement else None,
                "src_in_frames": placement.src_in_frames if placement else None,
                "src_out_frames": placement.src_out_frames if placement else None,
                "rec_in_frames": placement.rec_in_frames if placement else None,
                "rec_out_frames": placement.rec_out_frames if placement else None,
                "placement_status": "placed" if placement else "before_sequence_origin",
            }
        )

    report = {
        "schema": "studio-ai-multicam-sync/2",
        "status": "synchronized",
        "reference_media_id": reference_media_id,
        "camera_count": len(camera_names),
        "file_count": len(media_files),
        "pairs": pair_reports,
        "files": file_reports,
        "excluded_files": excluded_files,
        "sample_rate": config.sync.sample_rate,
        "sequence_fps": {
            "numerator": config.export.sequence_fps_num,
            "denominator": config.export.sequence_fps_den,
        },
        "source_policy": "read_only",
        "extraction_method": "pinned_ffmpeg_pcm_wav",
        "timeline_plan_generated": True,
        "timeline_alignment_applied": False,
        "timeline_track_count": len({p.track for p in plan.placements}),
    }
    writer.write_json("sync_report.json", report)
    return report
