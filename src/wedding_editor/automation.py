"""One-command local pipeline: indexed media -> shots -> EDL -> Premiere XML.

The pipeline reads source media only through the protected analysis runner and
writes every artifact into a newly claimed output directory. It never edits
source files or an existing Premiere project.
"""

from __future__ import annotations

import json
import math
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from wedding_editor.analysis import params_from_config
from wedding_editor.analysis.edl_builder import build_edl
from wedding_editor.analysis.media_model import build_media_file
from wedding_editor.analysis.quality import score_documents
from wedding_editor.analysis.runner import run_scene_detection
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.analysis.sync_runner import run_audio_sync
from wedding_editor.analysis.timeline_adapter import project_to_edl_v3
from wedding_editor.analysis.timeline_v3_xml_exporter import build_fcp7_xml_v3
from wedding_editor.analysis.xml_exporter import AudioStreamInfo, build_fcp7_xml
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import load_profile_catalog
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDLSchema
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader
from wedding_editor.core.timeline_models import (
    AudioPlacement,
    AudioStream,
    ClipKind,
    MediaAsset,
    SequenceSettings,
    TimelineClip,
    TimelineProject,
    TimelineTrack,
    TrackKind,
)
from wedding_editor.render.edl_adapter import build_render_job_from_edl
from wedding_editor.render.plan import ResolvedAudioAsset, ResolvedAudioStream, ResolvedMediaAsset
from wedding_editor.render.presets import get_render_preset


def _claim_output(policy: ProtectionPolicy) -> SafeWriter:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for suffix in range(100):
        tail = "" if suffix == 0 else f"-{suffix:02d}"
        writer = SafeWriter(policy.output_root / f"auto-edit-{stamp}{tail}")
        try:
            writer.ensure_root(fresh=True)
        except FileExistsError:
            continue
        return writer
    raise MediaError("Yangi avtomatik montaj papkasini egallab bo'lmadi.")


def _round_nonnegative_fraction(value: Fraction) -> int:
    if value < 0:
        raise MediaError("Audio stream timing cannot be negative.")
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def _audio_streams_from_record(record: dict[str, Any]) -> tuple[AudioStreamInfo, ...]:
    """Build exact audio timing metadata from the read-only ffprobe index."""
    raw_streams = record.get("streams", [])
    if not isinstance(raw_streams, list):
        raise MediaError("Media index streams must be a list.")
    result: list[AudioStreamInfo] = []
    for track_index, stream in enumerate(
        (
            item
            for item in raw_streams
            if isinstance(item, dict) and item.get("codec_type") == "audio"
        ),
        start=1,
    ):
        try:
            sample_rate = int(stream["sample_rate"])
            channels = int(stream["channels"])
            if stream.get("duration_ts") not in (None, "", "N/A") and stream.get("time_base"):
                duration_seconds = Fraction(int(stream["duration_ts"])) * Fraction(
                    str(stream["time_base"])
                )
            elif stream.get("duration") not in (None, "", "N/A"):
                duration_seconds = Fraction(str(stream["duration"]))
            elif record.get("duration_seconds") not in (None, "", "N/A"):
                duration_seconds = Fraction(str(record["duration_seconds"]))
            else:
                raise ValueError("audio stream duration metadata is missing")
            duration_samples = _round_nonnegative_fraction(duration_seconds * sample_rate)

            if stream.get("start_pts") not in (None, "", "N/A") and stream.get("time_base"):
                start_seconds = Fraction(int(stream["start_pts"])) * Fraction(
                    str(stream["time_base"])
                )
            elif stream.get("start_time") not in (None, "", "N/A"):
                start_seconds = Fraction(str(stream["start_time"]))
            else:
                start_seconds = Fraction(0)
            start_offset_samples = _round_nonnegative_fraction(abs(start_seconds) * sample_rate)
            if start_seconds < 0:
                raise ValueError("negative audio stream start time is not supported")
            result.append(
                AudioStreamInfo(
                    track_index=track_index,
                    sample_rate=sample_rate,
                    channels=channels,
                    duration_samples=duration_samples,
                    start_offset_samples=start_offset_samples,
                )
            )
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise MediaError(
                "Audio stream metadata is incomplete or unsupported: "
                f"{record.get('relative_path')}",
                hint=str(exc),
            ) from exc
    return tuple(result)


def _resolved_audio_streams_from_record(record: dict[str, Any]) -> tuple[ResolvedAudioStream, ...]:
    """Convert indexed audio stream timing to trusted render metadata."""
    streams = _audio_streams_from_record(record)
    return tuple(
        ResolvedAudioStream(
            stream_id=f"a:{index}",
            sample_rate=stream.sample_rate,
            channels=stream.channels,
            duration_samples=stream.duration_samples,
            start_offset_samples=stream.start_offset_samples,
        )
        for index, stream in enumerate(streams)
    )



def _multicam_project_from_sync_report(
    records: list[dict[str, Any]],
    sync_report: dict[str, Any],
    *,
    config: AppConfig,
    profile_id: str | None,
    project_name: str,
) -> TimelineProject:
    """Build an editable V3 multi-track project from verified per-file offsets."""
    if sync_report.get("status") != "synchronized":
        raise MediaError("Multicamera timeline requires a fully synchronized file graph.")
    file_entries = sync_report.get("files")
    if not isinstance(file_entries, list) or not file_entries:
        raise MediaError("Multicamera sync report has no per-file placements.")
    reference_id = str(sync_report.get("reference_media_id", ""))
    record_by_id = {
        str(record.get("id")): record
        for record in records
        if isinstance(record, dict) and record.get("id") is not None
    }
    included_ids = {
        str(item.get("media_id")) for item in file_entries if isinstance(item, dict)
    }
    media_by_id = {
        media_id: build_media_file(record_by_id[media_id])
        for media_id in included_ids
        if media_id in record_by_id
    }
    placed_entries = [
        item
        for item in file_entries
        if isinstance(item, dict)
        and item.get("placement_status") == "placed"
        and item.get("track") is not None
    ]
    reference_entry = next(
        (item for item in placed_entries if str(item.get("media_id")) == reference_id),
        None,
    )
    if reference_entry is None:
        raise MediaError("Reference media has no valid sequence placement.")

    overlay_keys = sorted(
        {
            (str(item["camera"]), int(item["track"]))
            for item in placed_entries
            if str(item.get("media_id")) != reference_id
        }
    )
    overlay_track_ids = {
        key: f"multicam-overlay-{index:02d}"
        for index, key in enumerate(overlay_keys, start=1)
    }
    tracks = [
        TimelineTrack(
            track_id="multicam-main",
            name=f"Main Camera: {reference_entry['camera']}",
            kind=TrackKind.VIDEO,
            order=0,
        )
    ]
    for index, key in enumerate(overlay_keys, start=1):
        tracks.append(
            TimelineTrack(
                track_id=overlay_track_ids[key],
                name=f"Camera {key[0]} Lane {key[1]}",
                kind=TrackKind.VIDEO_OVERLAY,
                order=index,
            )
        )
    tracks.append(
        TimelineTrack(
            track_id="multicam-original-audio",
            name="Reference Camera Audio",
            kind=TrackKind.AUDIO_SOURCE,
            order=len(tracks),
        )
    )

    assets: list[MediaAsset] = []
    clips: list[TimelineClip] = []
    for item in placed_entries:
        media_id = str(item["media_id"])
        media = media_by_id.get(media_id)
        record = record_by_id.get(media_id)
        if media is None or record is None:
            raise MediaError(f"Multicamera placement references missing media: {media_id}")
        raw_streams = _audio_streams_from_record(record)
        audio_streams = tuple(
            AudioStream(
                stream_id=f"a:{stream.track_index}",
                sample_rate=stream.sample_rate,
                channels=stream.channels,
                duration_samples=stream.duration_samples,
            )
            for stream in raw_streams
        )
        assets.append(
            MediaAsset(
                media_id=media_id,
                media_type="video",
                media_ref=media.path,
                duration_frames=media.duration_frames,
                fps_num=media.fps_num,
                fps_den=media.fps_den,
                audio_streams=audio_streams,
            )
        )

        is_reference = media_id == reference_id
        track_id = (
            "multicam-main"
            if is_reference
            else overlay_track_ids[(media.camera, int(item["track"]))]
        )
        audio_placement: AudioPlacement | None = None
        if is_reference and raw_streams:
            stream = raw_streams[0]
            sample_start = _round_nonnegative_fraction(
                Fraction(
                    int(item["src_in_frames"]) * media.fps_den * stream.sample_rate,
                    media.fps_num,
                )
            )
            sample_end = _round_nonnegative_fraction(
                Fraction(
                    int(item["src_out_frames"]) * media.fps_den * stream.sample_rate,
                    media.fps_num,
                )
            )
            if (
                stream.start_offset_samples == 0
                and 0 <= sample_start < sample_end <= stream.duration_samples
            ):
                audio_placement = AudioPlacement(
                    stream_id=f"a:{stream.track_index}",
                    sample_rate=stream.sample_rate,
                    sample_start=sample_start,
                    sample_end=sample_end,
                    source_audio_policy="retain",
                )
        clips.append(
            TimelineClip(
                clip_id=f"multicam-{media_id}",
                track_id=track_id,
                kind=ClipKind.VIDEO,
                timeline_start_frame=int(item["rec_in_frames"]),
                timeline_end_frame=int(item["rec_out_frames"]),
                media_id=media_id,
                source_in_frame=int(item["src_in_frames"]),
                source_out_frame=int(item["src_out_frames"]),
                source_fps_num=media.fps_num,
                source_fps_den=media.fps_den,
                audio=audio_placement,
            )
        )

    if not any(clip.track_id == "multicam-main" for clip in clips):
        raise MediaError("Multicamera project has no MAIN_VIDEO clip.")
    total_frames = max(clip.timeline_end_frame for clip in clips)
    return TimelineProject(
        project_id=f"multicam-{project_name}",
        name=project_name,
        sequence=SequenceSettings(
            width=config.export.width,
            height=config.export.height,
            fps_num=config.export.sequence_fps_num,
            fps_den=config.export.sequence_fps_den,
            audio_sample_rate=config.export.audio_rate,
            duration_frames=total_frames,
        ),
        tracks=tuple(tracks),
        media=tuple(assets),
        clips=tuple(clips),
        creative_profile_id=profile_id,
    )


def run_auto_pipeline(
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    limit: int | None = None,
    sequence_name: str = "AI Editor Auto Edit",
    profile_id: str | None = None,
    render_preset_id: str = "h264_delivery",
) -> dict[str, Any]:
    """Create a complete analysis package and FCP7 XML for Premiere import.

    This prepares the edit automatically. It deliberately does not launch,
    control, or modify Premiere Pro; that requires the separately installed
    local Premiere bridge and explicit user approval.
    """
    index_file = index_path.resolve(strict=True)
    if policy.role_of(index_file) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise MediaError("Media index tasdiqlangan manba yoki output ichida bo'lishi kerak.")
    if policy.role_of(policy.output_root) is not PathRole.OUTPUT:
        raise MediaError("Output root himoya siyosatida OUTPUT sifatida tasdiqlanmagan.")

    profile_catalog = load_profile_catalog()
    profile = profile_catalog.get(profile_id) if profile_id is not None else None
    sync_config = config
    if profile is not None:
        sync_export = config.export.model_copy(
            update={
                "sequence_fps_num": profile.fps_num,
                "sequence_fps_den": profile.fps_den,
                "width": profile.width,
                "height": profile.height,
            }
        )
        sync_config = config.model_copy(update={"export": sync_export})

    try:
        payload = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MediaError("Media index JSON o'qilmadi.", hint=str(exc)) from exc
    if not isinstance(payload, dict) or payload.get("schema") != "wedding-media-index/1":
        raise MediaError("Media index sxemasi wedding-media-index/1 bo'lishi kerak.")
    source_root = Path(str(payload.get("source_root", ""))).resolve(strict=True)
    if policy.role_of(source_root) is not PathRole.SOURCE:
        raise MediaError("Media index source_root tasdiqlangan SOURCE emas.")
    records = payload.get("files")
    if not isinstance(records, list) or not records:
        raise MediaError("Media index ichida fayllar ro'yxati bo'sh.")
    video_exts = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}
    video_records = [
        item
        for item in records
        if isinstance(item, dict) and str(item.get("extension", "")).casefold() in video_exts
    ]
    if limit is not None:
        if limit < 1:
            raise ValueError("limit 1 yoki undan katta bo'lishi kerak.")
        video_records = video_records[:limit]
    if not video_records:
        raise MediaError("Tahlil qilish uchun video topilmadi.")

    writer = _claim_output(policy)
    analysis_modules = (
        set(profile.analysis_modules)
        if profile is not None
        else {"scene_detection", "quality_scoring", "camera_sync"}
    )
    if "camera_sync" in analysis_modules:
        sync_report = run_audio_sync(
            video_records,
            source_root=source_root,
            config=sync_config,
            policy=policy,
            writer=writer,
        )
    else:
        sync_report = {
            "schema": "ai-editor-sync-report/1",
            "status": "skipped_by_profile",
            "reason": "The selected creative profile does not require camera audio sync.",
            "profile_id": profile.profile_id if profile is not None else None,
            "source_policy": "read_only",
        }
        writer.write_json("sync_report.json", sync_report)
    analysis = run_scene_detection(
        index_file,
        policy=policy,
        writer=writer,
        params=params_from_config(config.analysis),
        limit=limit,
    )
    if analysis["failed"]:
        raise MediaError(
            "Ayrim videolar tahlildan o'tmadi. Xavfsizlik uchun XML eksport to'xtatildi.",
            hint=json.dumps(analysis["failed"], ensure_ascii=False),
        )
    shots_path = writer.path("shots.json")
    try:
        shots_payload = json.loads(shots_path.read_text(encoding="utf-8"))
        if shots_payload.get("schema") != SHOTS_SCHEMA:
            raise ValueError("Unsupported shots schema")
        documents = tuple(ShotsDocument.model_validate(item) for item in shots_payload["media"])
        for document in documents:
            document.validate_invariants()
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise MediaError(
            "Tahlil natijasidagi shots.json validatsiyadan o'tmadi.", hint=str(exc)
        ) from exc

    sequence = EDLSchema(
        sequence_fps_num=profile.fps_num if profile else config.export.sequence_fps_num,
        sequence_fps_den=profile.fps_den if profile else config.export.sequence_fps_den,
        width=profile.width if profile else config.export.width,
        height=profile.height if profile else config.export.height,
        audio_rate=config.export.audio_rate,
    )
    resolved_sequence_name = (
        f"{profile.name} - Auto Edit"
        if profile is not None and sequence_name == "AI Editor Auto Edit"
        else sequence_name
    )
    selected_ids = {document.media_id for document in documents}
    record_by_id = {
        str(item.get("id")): item for item in video_records if item.get("id") is not None
    }
    media_paths: dict[str, str | Path] = {}
    media_durations: dict[str, int] = {}
    audio_streams: dict[str, tuple[AudioStreamInfo, ...]] = {}
    for media_id in selected_ids:
        record = record_by_id.get(media_id)
        if record is None:
            raise MediaError(f"EDL media ID indexda topilmadi: {media_id}")
        media = build_media_file(record)
        source_path = (source_root / media.path).resolve(strict=True)
        if policy.role_of(source_path) is not PathRole.SOURCE or not source_path.is_file():
            raise MediaError(f"Manba fayli SOURCE chegarasidan tashqarida: {media.path}")
        media_paths[media_id] = str(source_path)
        media_durations[media_id] = media.duration_frames
        audio_streams[media_id] = _audio_streams_from_record(record)

    quality_report = score_documents(
        documents,
        {media_id: Path(path) for media_id, path in media_paths.items()},
        policy=policy,
        reader=SourceReader(policy),
        profile=profile,
    )

    audio_extensions = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
    audio_candidates = [
        item
        for item in records
        if isinstance(item, dict)
        and str(item.get("extension", "")).casefold() in audio_extensions
        and isinstance(item.get("streams"), list)
        and isinstance(item.get("duration_seconds"), (int, float))
        and not isinstance(item.get("duration_seconds"), bool)
        and math.isfinite(float(item["duration_seconds"]))
        and float(item["duration_seconds"]) > 0
        and any(
            isinstance(stream, dict) and stream.get("codec_type") == "audio"
            for stream in item["streams"]
        )
    ]
    music_record = max(
        audio_candidates,
        key=lambda item: float(item.get("duration_seconds", 0.0) or 0.0),
        default=None,
    )
    music_path: Path | None = None
    music_duration_frames: int | None = None
    music_id: str | None = None
    if music_record is not None:
        relative_music = Path(str(music_record.get("relative_path", "")))
        if relative_music.is_absolute() or ".." in relative_music.parts:
            raise MediaError("Music path escapes the approved source root.")
        music_path = (source_root / relative_music).resolve(strict=True)
        if (
            not music_path.is_file()
            or not music_path.is_relative_to(source_root)
            or policy.role_of(music_path) is not PathRole.SOURCE
        ):
            raise MediaError("Music source is outside the approved SOURCE root.")
        try:
            music_seconds = float(music_record["duration_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise MediaError("Music duration is missing or invalid.") from exc
        if not math.isfinite(music_seconds) or music_seconds <= 0:
            raise MediaError("Music duration must be a positive finite value.")
        music_duration_frames = round(music_seconds * sequence.fps)
        music_id = str(music_record.get("id", "")) or None

    edl = build_edl(
        documents,
        selected_shot_ids=quality_report["selected_shot_ids"],
        sequence=sequence,
        music_id=music_id,
    )

    render_job_report: dict[str, Any] = {
        "schema": "ai-editor-render-job-report/1",
        "status": "not_requested_without_creative_profile",
        "ready": False,
        "blockers": ["creative_profile_required_for_render_job"],
        "manifest": None,
        "execution": "not_started",
        "audio_status": "not_rendered",
    }
    if profile is not None:
        trusted_media_index: dict[str, ResolvedMediaAsset] = {}
        source_reader = SourceReader(policy)
        for media_id, source_value in media_paths.items():
            record = record_by_id[media_id]
            media = build_media_file(record)
            source_path = Path(source_value)
            digest = source_reader.check(source_path)
            if media.sha256 is not None and media.sha256 != digest.sha256:
                raise MediaError(f"Media index SHA-256 manba fayliga mos kelmadi: {media_id}")
            video_streams = [
                stream
                for stream in record.get("streams", [])
                if isinstance(stream, dict) and stream.get("codec_type") == "video"
            ]
            if not video_streams:
                raise MediaError(f"Video stream metadata topilmadi: {media_id}")
            trusted_media_index[media_id] = ResolvedMediaAsset(
                media_id=media_id,
                media_type="VIDEO",
                source_path=str(source_path),
                sha256=digest.sha256,
                duration_frames=media.duration_frames,
                fps_num=media.fps_num,
                fps_den=media.fps_den,
                video_stream_id="v:0",
                audio_streams=_resolved_audio_streams_from_record(record),
            )
        preset = get_render_preset(render_preset_id)
        music_asset: ResolvedAudioAsset | None = None
        if music_path is not None and music_record is not None:
            music_digest = source_reader.check(music_path)
            indexed_music_hash = music_record.get("sha256")
            if indexed_music_hash is not None and indexed_music_hash != music_digest.sha256:
                raise MediaError("Music media index SHA-256 manba fayliga mos kelmadi.")
            music_streams = _resolved_audio_streams_from_record(music_record)
            music_asset = ResolvedAudioAsset(
                media_id=music_id or str(music_record.get("id", "music")),
                source_path=str(music_path),
                sha256=music_digest.sha256,
                audio_streams=music_streams,
            )
        extension = ".mov" if preset.container == "mov" else ".mp4"
        render_output_path = writer.root / f"final{extension}"
        build_report = build_render_job_from_edl(
            edl,
            profile=profile,
            preset=preset,
            trusted_media_index=trusted_media_index,
            job_id=writer.root.name,
            output_path=render_output_path,
            music_asset=music_asset,
        )
        audio_roles = (
            {item.role for item in build_report.job.plan.audio_inputs}
            if build_report.job is not None
            else set()
        )
        if not build_report.ready:
            audio_status = "blocked"
        elif {"ORIGINAL_AUDIO", "MUSIC"}.issubset(audio_roles):
            audio_status = "mixed_original_audio_and_music"
        elif "MUSIC" in audio_roles:
            audio_status = "music_only"
        elif "ORIGINAL_AUDIO" in audio_roles:
            audio_status = "original_audio_only"
        else:
            audio_status = "no_audio_sources"
        render_job_report = {
            "schema": "ai-editor-render-job-report/1",
            "status": "ready" if build_report.ready else "blocked",
            "ready": build_report.ready,
            "blockers": list(build_report.blockers),
            "manifest": str(writer.root / "render_job.json") if build_report.ready else None,
            "execution": "not_started",
            "audio_status": audio_status,
            "audio_input_count": (
                len(build_report.job.plan.audio_inputs) if build_report.job is not None else 0
            ),
            "preset_id": preset.preset_id,
        }
        if build_report.ready and build_report.job is not None:
            writer.write_json("render_job.json", build_report.job.model_dump(mode="json"))
        writer.write_json("render_job_report.json", render_job_report)

    xml_text = build_fcp7_xml(
        edl,
        media_paths,
        media_durations=media_durations,
        sequence_name=resolved_sequence_name,
        music_path=music_path,
        music_duration_frames=music_duration_frames,
        audio_streams=audio_streams,
    )
    multicam_timeline_report: dict[str, Any] | None = None
    if sync_report.get("status") == "synchronized":
        multicam_project = _multicam_project_from_sync_report(
            video_records,
            sync_report,
            config=sync_config,
            profile_id=profile.profile_id if profile is not None else None,
            project_name=f"{resolved_sequence_name} - Multicam",
        )
        multicam_timeline_report = export_project_timeline(
            multicam_project,
            source_root=source_root,
            policy=policy,
            include_fcp7_xml=True,
        )
    writer.write_json("quality_report.json", quality_report)
    writer.write_json("edl.json", edl.model_dump(mode="json"))
    writer.write_text("premiere_import.xml", xml_text)
    report = {
        "schema": "ai-editor-auto-run/1",
        "status": "ready_for_premiere_import",
        "project_type": profile.project_type if profile is not None else None,
        "creative_profile": (
            {
                "id": profile.profile_id,
                "name": profile.name,
                "aspect_ratio": profile.aspect_ratio,
                "sequence_fps_num": profile.fps_num,
                "sequence_fps_den": profile.fps_den,
                "width": profile.width,
                "height": profile.height,
            }
            if profile is not None
            else None
        ),
        "analysis_modules_selected": sorted(analysis_modules),
        "analysis_modules_applied": sorted(
            module
            for module in analysis_modules
            if module in {"scene_detection", "quality_scoring"}
            or (module == "camera_sync" and sync_report["status"] != "skipped_by_profile")
        ),
        "analysis_modules_skipped": (
            ["camera_sync"] if "camera_sync" not in analysis_modules else []
        ),
        "profile_settings_applied": (
            ["sequence_format", "sequence_name"]
            + (["camera_sync"] if "camera_sync" in analysis_modules else [])
            if profile is not None
            else ["user_export_configuration"]
        ),
        "profile_settings_pending": (
            ["shot_pacing", "transition_effects", "color_look", "beat_sync"]
            if profile is not None
            else []
        ),
        "source_index": str(index_file),
        "source_files": len(documents),
        "shots": sum(len(item.shots) for item in documents),
        "selected_shots": len(quality_report["selected_shot_ids"]),
        "quality_report": str(writer.root / "quality_report.json"),
        "music_included": music_path is not None,
        "original_audio_included": any(audio_streams.values()),
        "original_audio_track_count": max(
            (len(streams) for streams in audio_streams.values()), default=0
        ),
        "music_source": str(music_path) if music_path is not None else None,
        "timeline_items": len(edl.items),
        "sequence": sequence.model_dump(mode="json"),
        "duration_seconds": edl.duration_seconds,
        "premiere_xml": str(writer.root / "premiere_import.xml"),
        "render_job": render_job_report,
        "render_audio_included": render_job_report.get("audio_input_count", 0) > 0,
        "render_music_included": render_job_report.get("audio_status")
        in {"mixed_original_audio_and_music", "music_only"},
        "edl_json": str(writer.root / "edl.json"),
        "sync_report": str(writer.root / "sync_report.json"),
        "sync_status": sync_report["status"],
        "multicam_timeline_status": (
            multicam_timeline_report["status"]
            if multicam_timeline_report is not None
            else "pending_sync_graph"
        ),
        "multicam_timeline_report": (
            multicam_timeline_report["timeline_report"]
            if multicam_timeline_report is not None
            else None
        ),
        "multicam_timeline_xml": (
            multicam_timeline_report["fcp7_xml"]
            if multicam_timeline_report is not None
            else None
        ),
        "preferred_premiere_xml": (
            multicam_timeline_report["fcp7_xml"]
            if multicam_timeline_report is not None
            else str(writer.root / "premiere_import.xml")
        ),
        "automatic_timeline_alignment": multicam_timeline_report is not None,
        "premiere_import_applied": False,
        "premiere_session_modified": False,
        "source_policy": "read_only",
        "premiere_project_modified": False,
        "cloud_transfer": False,
    }
    writer.write_json("auto_report.json", report)
    return report


def export_project_timeline(
    project: TimelineProject,
    *,
    source_root: Path,
    policy: ProtectionPolicy,
    include_fcp7_xml: bool = False,
) -> dict[str, Any]:
    """Validate a project timeline and safely publish its normalized EDL V3.

    This is a separate V3 export entry point. It does not alter the established
    V2 auto pipeline, open source media, or control Premiere. Optional XML
    generation uses the pure V3 serializer and fails closed on unsupported data.
    Source references are resolved and checked against the approved SOURCE
    root; only derived JSON artifacts are written below a fresh output folder.
    """
    try:
        approved_source_root = source_root.resolve(strict=True)
    except OSError as exc:
        raise MediaError(
            "Approved source root does not exist or cannot be resolved.",
            hint=str(exc),
        ) from exc
    if policy.role_of(approved_source_root) is not PathRole.SOURCE:
        raise MediaError("Project source root is not an approved SOURCE directory.")
    if policy.role_of(policy.output_root) is not PathRole.OUTPUT:
        raise MediaError("Output root is not approved as OUTPUT.")

    resolved_media: dict[str, Path] = {}
    seen_paths: set[str] = set()
    for asset in project.media:
        relative = Path(asset.media_ref)
        if relative.is_absolute() or relative.drive or ".." in relative.parts:
            raise MediaError(
                f"Unsafe project media reference for {asset.media_id}: {asset.media_ref}"
            )
        try:
            source_path = (approved_source_root / relative).resolve(strict=True)
        except OSError as exc:
            raise MediaError(
                f"Project media is missing or cannot be resolved: {asset.media_id}",
                hint=str(exc),
            ) from exc
        if (
            not source_path.is_file()
            or not source_path.is_relative_to(approved_source_root)
            or policy.role_of(source_path) is not PathRole.SOURCE
        ):
            raise MediaError(f"Project media is outside the approved SOURCE root: {asset.media_id}")
        path_key = str(source_path).casefold()
        if path_key in seen_paths:
            raise MediaError(
                f"Multiple project media IDs resolve to the same source path: {asset.media_ref}"
            )
        seen_paths.add(path_key)
        resolved_media[asset.media_id] = source_path

    timeline = project_to_edl_v3(project)
    media_manifest = {
        "schema": "ai-editor-media-manifest/1",
        "path_policy": "relative_to_approved_source_root",
        "content_hashes_generated": False,
        "media": [
            {
                "media_id": asset.media_id,
                "media_ref": asset.media_ref,
                "media_type": asset.media_type,
                "duration_frames": asset.duration_frames,
                "fps_num": asset.fps_num,
                "fps_den": asset.fps_den,
                "audio_streams": [stream.model_dump(mode="json") for stream in asset.audio_streams],
            }
            for asset in project.media
        ],
    }
    xml_text: str | None = None
    if include_fcp7_xml:
        xml_text = build_fcp7_xml_v3(
            timeline,
            resolved_media,
            media_manifest=media_manifest,
            sequence_name=project.name,
        )

    writer = _claim_output(policy)
    writer.write_json("edl_v3.json", timeline.model_dump(mode="json"))
    writer.write_json("media_manifest.json", media_manifest)
    if xml_text is not None:
        writer.write_text("timeline_v3.xml", xml_text)
    report = {
        "schema": "ai-editor-project-timeline-export/1",
        "status": "validated_edl_v3",
        "project_id": project.project_id,
        "project_name": project.name,
        "project_schema_id": project.schema_id,
        "creative_profile_id": project.creative_profile_id,
        "source_files_validated": len(resolved_media),
        "video_track_count": sum(track.media_type == "VIDEO" for track in timeline.tracks),
        "audio_track_count": sum(track.media_type == "AUDIO" for track in timeline.tracks),
        "video_clip_count": sum(clip.media_type == "VIDEO" for clip in timeline.clips),
        "audio_clip_count": sum(clip.media_type == "AUDIO" for clip in timeline.clips),
        "transition_count": len(timeline.transitions),
        "duration_frames": timeline.total_frames,
        "sequence": timeline.sequence.model_dump(mode="json"),
        "edl_v3_json": str(writer.root / "edl_v3.json"),
        "media_manifest": str(writer.root / "media_manifest.json"),
        "timeline_report": str(writer.root / "timeline_report.json"),
        "xml_export_status": "written" if xml_text is not None else "pending_v3_serializer",
        "fcp7_xml": str(writer.root / "timeline_v3.xml") if xml_text is not None else None,
        "source_policy": "read_only",
        "source_media_opened": False,
        "source_media_modified": False,
        "premiere_project_modified": False,
        "cloud_transfer": False,
    }
    writer.write_json("timeline_report.json", report)
    return report
