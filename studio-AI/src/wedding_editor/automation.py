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

import soundfile as sf  # type: ignore[import-untyped]

from wedding_editor.analysis import params_from_config
from wedding_editor.analysis.audio_engine import build_audio_plan, detect_speech_pauses
from wedding_editor.analysis.beat_sync import (
    BeatMarker,
    apply_shot_pacing_and_beats,
    extract_music_beats,
)
from wedding_editor.analysis.edit_preservation import (
    PreservedEditReport,
    SequenceSnapshot,
    merge_with_preserved_edits,
)
from wedding_editor.analysis.edl_builder import build_edl, extract_media_sync_offsets
from wedding_editor.analysis.media_model import build_media_file
from wedding_editor.analysis.motion_engine import build_motion_plan
from wedding_editor.analysis.qc_inspector import inspect_delivery_qc
from wedding_editor.analysis.quality import score_documents
from wedding_editor.analysis.runner import run_scene_detection
from wedding_editor.analysis.scene_intelligence import build_scene_index
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.analysis.sync_runner import run_audio_sync
from wedding_editor.analysis.text_engine import (
    SubtitleCue,
    SupportedLanguage,
    align_transcript_to_speech_intervals,
    build_text_plan,
    export_srt,
    export_vtt,
    load_asr_transcript_json,
)
from wedding_editor.analysis.timeline_adapter import project_to_edl_v3
from wedding_editor.analysis.timeline_v3_xml_exporter import build_fcp7_xml_v3
from wedding_editor.analysis.xml_exporter import AudioStreamInfo, build_fcp7_xml
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_memory import HybridCreativeMemory
from wedding_editor.core.creative_profiles import (
    CreativeProfile,
    build_timeline_template,
    load_profile_catalog,
)
from wedding_editor.core.errors import MediaError
from wedding_editor.core.model_router import ModelRouter
from wedding_editor.core.models import EDL, EDLSchema
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader
from wedding_editor.core.timeline_models import TimelineProject
from wedding_editor.core.timeline_v3 import (
    AudioClip,
    TimelineSequence,
    TimelineTrack,
    TimelineTransition,
    TimelineV3,
    VideoClip,
)
from wedding_editor.licensing import evaluate_local_license
from wedding_editor.render.edl_adapter import (
    build_render_job_from_edl,
    build_render_job_from_timeline_v3,
)
from wedding_editor.render.plan import ResolvedAudioAsset, ResolvedAudioStream, ResolvedMediaAsset
from wedding_editor.render.presets import RenderPreset, get_render_preset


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


def _build_auto_v3_timeline(
    edl: EDL,
    *,
    profile: CreativeProfile,
    media_durations: dict[str, int],
    audio_streams: dict[str, tuple[AudioStreamInfo, ...]],
    music_id: str | None,
    music_record: dict[str, Any] | None,
) -> tuple[TimelineV3, bool]:
    """Convert auto EDL + profile look & transition settings into validated TimelineV3."""
    template = build_timeline_template(profile)
    color_look = (
        template.default_color_look if profile.color_look != "neutral" else None
    )
    main_track = next(
        track for track in template.tracks if track.role == "MAIN_VIDEO"
    )
    orig_track = next(
        (track for track in template.tracks if track.role == "ORIGINAL_AUDIO"),
        None,
    )
    music_track = next(
        (track for track in template.tracks if track.role == "MUSIC"),
        None,
    )

    trans_frames = profile.transition_frames if profile.transition != "cut" else 0
    clips: list[VideoClip] = []
    audio_clips: list[AudioClip] = []
    transitions: list[TimelineTransition] = []

    cursor = 0
    for idx, item in enumerate(edl.items):
        rec_len = item.rec_out_frames - item.rec_in_frames
        overlap = 0
        if idx > 0 and trans_frames > 0 and clips:
            prev_len = clips[-1].record_duration_frames
            if prev_len >= trans_frames * 2 + 2 and rec_len >= trans_frames * 2 + 2:
                overlap = trans_frames
        rec_in = max(0, cursor - overlap)
        rec_out = rec_in + rec_len
        clip_id = f"auto-v3-clip-{idx:04d}"
        dur = max(item.src_out_frames, media_durations.get(item.media_id, item.src_out_frames))
        vclip = VideoClip(
            clip_id=clip_id,
            track_id=main_track.track_id,
            media_id=item.media_id,
            source_in_frames=item.src_in_frames,
            source_out_frames=item.src_out_frames,
            source_duration_frames=dur,
            source_fps_num=item.src_fps_num,
            source_fps_den=item.src_fps_den,
            record_in_frames=rec_in,
            record_out_frames=rec_out,
            color_look=color_look,
        )
        if overlap > 0 and clips:
            transitions.append(
                TimelineTransition(
                    transition_id=f"auto-tr-{idx:04d}",
                    from_clip_id=clips[-1].clip_id,
                    to_clip_id=clip_id,
                    kind=profile.transition,  # type: ignore[arg-type]
                    duration_frames=overlap,
                    alignment="center",
                )
            )
        clips.append(vclip)
        cursor = rec_out

        if orig_track is not None:
            streams = audio_streams.get(item.media_id, ())
            if streams:
                st = streams[0]
                src_in_s = _round_nonnegative_fraction(
                    Fraction(
                        item.src_in_frames * st.sample_rate * item.src_fps_den,
                        item.src_fps_num,
                    )
                )
                src_out_s = _round_nonnegative_fraction(
                    Fraction(
                        item.src_out_frames * st.sample_rate * item.src_fps_den,
                        item.src_fps_num,
                    )
                )
                if 0 <= src_in_s < src_out_s <= st.duration_samples:
                    audio_clips.append(
                        AudioClip(
                            clip_id=f"auto-v3-orig-{idx:04d}",
                            track_id=orig_track.track_id,
                            media_id=item.media_id,
                            source_stream_id="a:0",
                            audio_role="ORIGINAL_AUDIO",
                            source_in_samples=src_in_s,
                            source_out_samples=src_out_s,
                            source_duration_samples=st.duration_samples,
                            source_sample_rate=st.sample_rate,
                            record_in_frames=rec_in,
                            record_out_frames=rec_out,
                            linked_clip_id=clip_id,
                        )
                    )

    if music_track is not None and music_id is not None and music_record is not None and clips:
        mstreams = _audio_streams_from_record(music_record)
        if mstreams:
            ms = mstreams[0]
            total_frames = clips[-1].record_out_frames
            seq_samples = _round_nonnegative_fraction(
                Fraction(total_frames * ms.sample_rate * profile.fps_den, profile.fps_num)
            )
            usable = min(ms.duration_samples, max(1, seq_samples))
            audio_clips.append(
                AudioClip(
                    clip_id="auto-v3-music-0001",
                    track_id=music_track.track_id,
                    media_id=music_id,
                    source_stream_id="a:0",
                    audio_role="MUSIC",
                    source_in_samples=0,
                    source_out_samples=usable,
                    source_duration_samples=ms.duration_samples,
                    source_sample_rate=ms.sample_rate,
                    record_in_frames=0,
                    record_out_frames=total_frames,
                )
            )

    active_tracks: list[TimelineTrack] = [main_track]
    if any(c.audio_role == "ORIGINAL_AUDIO" for c in audio_clips) and orig_track is not None:
        active_tracks.append(orig_track)
    if any(c.audio_role == "MUSIC" for c in audio_clips) and music_track is not None:
        active_tracks.append(music_track)

    seq = TimelineSequence(
        fps_num=profile.fps_num,
        fps_den=profile.fps_den,
        width=profile.width,
        height=profile.height,
        audio_sample_rate=edl.sequence.audio_rate,
    )
    timeline = TimelineV3(
        sequence=seq,
        tracks=tuple(active_tracks),
        clips=tuple([*clips, *audio_clips]),
        transitions=tuple(transitions),
    )
    return timeline, bool(transitions)


def _load_decoded_audio_for_plan(
    writer: SafeWriter,
) -> tuple[Any, int] | None:
    """Reuse already-extracted WAV in beats/ or sync_audio/ for real loudness QC."""
    for folder in ("sync_audio", "beats"):
        candidate_dir = writer.root / folder
        if candidate_dir.is_dir():
            for wav_file in sorted(candidate_dir.glob("*.wav")):
                try:
                    samples, rate = sf.read(wav_file, dtype="float32", always_2d=False)
                    if getattr(samples, "size", 0) > 0:
                        return samples, int(rate)
                except Exception:
                    continue
    return None


def run_auto_pipeline(
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    limit: int | None = None,
    sequence_name: str = "AI Editor Auto Edit",
    profile_id: str | None = None,
    render_preset_id: str = "h264_delivery",
    transcript_path: Path | None = None,
    subtitle_language: SupportedLanguage = "uz",
    creative_memory: HybridCreativeMemory | None = None,
    user_sequence_snapshot: SequenceSnapshot | None = None,
    previous_edl: EDL | None = None,
    enforce_license: bool = False,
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

    license_decision = evaluate_local_license()
    if enforce_license and not license_decision.can_start_jobs:
        raise MediaError(
            f"Faol litsenziya talab qilinadi ({license_decision.state}: {license_decision.reason})."
        )

    profile_catalog = load_profile_catalog()
    profile = profile_catalog.get(profile_id) if profile_id is not None else None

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
            config=config,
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

    sync_offsets = extract_media_sync_offsets(sync_report, video_records)
    timeline_aligned = bool(sync_offsets and sync_report.get("status") == "synchronized")
    edl = build_edl(
        documents,
        selected_shot_ids=quality_report["selected_shot_ids"],
        sequence=sequence,
        music_id=music_id,
        sync_offsets=sync_offsets if timeline_aligned else None,
    )
    beats_report: dict[str, Any] | None = None
    beat_markers: tuple[BeatMarker, ...] = ()
    beat_sync_applied = False
    shot_pacing_applied = False
    if profile is not None:
        effective_profile = profile
        if creative_memory is not None:
            min_s, max_s = creative_memory.effective_shot_bounds(
                profile.profile_id,
                base_min=profile.shot_min_seconds,
                base_max=profile.shot_max_seconds,
            )
            effective_profile = profile.model_copy(
                update={"shot_min_seconds": min_s, "shot_max_seconds": max_s}
            )
        if effective_profile.music_sync and music_path is not None:
            beats_report, beat_markers = extract_music_beats(
                music_path,
                source_root=source_root,
                config=config,
                policy=policy,
                writer=writer,
                sequence=sequence,
            )
        edl, pacing_stats = apply_shot_pacing_and_beats(
            edl,
            profile=effective_profile,
            beats=beat_markers,
        )
        shot_pacing_applied = True
        beat_sync_applied = pacing_stats.beat_sync_applied

    preservation_report: PreservedEditReport | None = None
    if user_sequence_snapshot is not None:
        edl, preservation_report = merge_with_preserved_edits(
            ai_edl=edl,
            previous_ai_edl=previous_edl,
            user_snapshot=user_sequence_snapshot,
            media_paths=media_paths,
        )
        writer.write_json(
            "edit_preservation.json",
            preservation_report.model_dump(mode="json", by_alias=True),
        )

    cam_dirs = {str(r.get("relative_path", "")).split("/")[0] for r in video_records}
    route_decision = ModelRouter().plan_route(
        clip_count=len(video_records),
        camera_count=max(1, len(cam_dirs)),
        has_transcript=transcript_path is not None,
        profile_id=profile.profile_id if profile is not None else "custom_flexible",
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
    trusted_media_index: dict[str, ResolvedMediaAsset] = {}
    music_asset: ResolvedAudioAsset | None = None
    active_preset: RenderPreset | None = None
    active_extension = ".mp4"
    render_job_v3_path: str | None = None
    if profile is not None:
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
        active_preset = preset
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
        active_extension = extension
        render_output_path = writer.root / f"final{extension}"
        build_report = build_render_job_from_edl(
            edl,
            profile=profile,
            preset=preset,
            trusted_media_index=trusted_media_index,
            job_id=writer.root.name,
            output_path=render_output_path,
            music_asset=music_asset,
            apply_profile_color_look=True,
            target_lufs=-14.0,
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
    decoded_audio = _load_decoded_audio_for_plan(writer)
    audio_samples = decoded_audio[0] if decoded_audio is not None else None
    audio_rate = decoded_audio[1] if decoded_audio is not None else 48000

    cues: tuple[SubtitleCue, ...] = ()
    effective_transcript = transcript_path
    if effective_transcript is None:
        for candidate in (source_root / "transcript.json", index_file.parent / "transcript.json"):
            if candidate.is_file():
                effective_transcript = candidate
                break
    if effective_transcript is not None:
        resolved_tr = effective_transcript.resolve(strict=True)
        if policy.role_of(resolved_tr) not in {PathRole.SOURCE, PathRole.OUTPUT}:
            raise MediaError("Transcript fayli tasdiqlangan SOURCE yoki OUTPUT ichida emas.")
        if resolved_tr.suffix.casefold() == ".json":
            cues = load_asr_transcript_json(resolved_tr)
        else:
            raw_lines = [
                line.strip()
                for line in resolved_tr.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            intervals = (
                detect_speech_pauses(audio_samples, audio_rate)
                if audio_samples is not None
                else ()
            )
            cues = align_transcript_to_speech_intervals(
                intervals,
                raw_lines,
                language=subtitle_language,
            )

    scene_index = build_scene_index(
        documents,
        quality_report=quality_report,
        profile_id=profile.profile_id if profile is not None else None,
    )
    audio_plan = build_audio_plan(
        profile_id=profile.profile_id if profile is not None else None,
        duration_seconds=edl.duration_seconds,
        has_original_audio=any(audio_streams.values()),
        has_music=music_path is not None,
        samples=audio_samples,
        sample_rate=audio_rate,
    )
    text_plan = build_text_plan(
        profile_id=profile.profile_id if profile is not None else None,
        language=subtitle_language,
        cues=cues,
        width=sequence.width,
        height=sequence.height,
    )
    motion_plan = build_motion_plan(
        profile,
        sequence_name=resolved_sequence_name,
        duration_frames=edl.total_frames,
    )

    edl_v3_path: str | None = None
    v3_xml_path: str | None = None
    color_look_applied = False
    transitions_applied = False
    if profile is not None:
        timeline_v3, transitions_applied = _build_auto_v3_timeline(
            edl,
            profile=profile,
            media_durations=media_durations,
            audio_streams=audio_streams,
            music_id=music_id,
            music_record=music_record,
        )
        color_look_applied = profile.color_look != "neutral"
        writer.write_json("edl_v3.json", timeline_v3.model_dump(mode="json"))
        edl_v3_path = str(writer.root / "edl_v3.json")
        if all(tr.kind == "dissolve" for tr in timeline_v3.transitions):
            xml_safe_clips = tuple(
                clip.model_copy(update={"color_look": None})
                if isinstance(clip, VideoClip)
                else clip
                for clip in timeline_v3.clips
            )
            xml_safe_v3 = timeline_v3.model_copy(update={"clips": xml_safe_clips})
            manifest_assets: list[dict[str, Any]] = []
            resolved_v3_paths: dict[str, Path] = {}
            for mid, spath in media_paths.items():
                resolved_v3_paths[mid] = Path(spath)
                rec = record_by_id[mid]
                mobj = build_media_file(rec)
                manifest_assets.append(
                    {
                        "media_id": mid,
                        "media_ref": mobj.path,
                        "media_type": "video",
                        "duration_frames": mobj.duration_frames,
                        "fps_num": mobj.fps_num,
                        "fps_den": mobj.fps_den,
                        "audio_streams": [
                            s.model_dump(mode="json")
                            for s in _resolved_audio_streams_from_record(rec)
                        ],
                    }
                )
            if music_path is not None and music_id is not None and music_record is not None:
                resolved_v3_paths[music_id] = music_path
                manifest_assets.append(
                    {
                        "media_id": music_id,
                        "media_ref": str(music_record.get("relative_path", music_path.name)),
                        "media_type": "audio",
                        "duration_frames": music_duration_frames or 1,
                        "fps_num": profile.fps_num,
                        "fps_den": profile.fps_den,
                        "audio_streams": [
                            s.model_dump(mode="json")
                            for s in _resolved_audio_streams_from_record(music_record)
                        ],
                    }
                )
            v3_xml_text = build_fcp7_xml_v3(
                xml_safe_v3,
                resolved_v3_paths,
                media_manifest={
                    "schema": "ai-editor-media-manifest/1",
                    "media": manifest_assets,
                },
                sequence_name=resolved_sequence_name,
            )
            writer.write_text("premiere_v3_import.xml", v3_xml_text)
            v3_xml_path = str(writer.root / "premiere_v3_import.xml")
        if active_preset is not None and trusted_media_index:
            v3_render_report = build_render_job_from_timeline_v3(
                timeline_v3,
                profile=profile,
                preset=active_preset,
                trusted_media_index=trusted_media_index,
                job_id=f"{writer.root.name}-v3",
                output_path=writer.root / f"final_v3{active_extension}",
                music_asset=music_asset,
                allow_transitions=True,
                target_lufs=-14.0,
            )
            if v3_render_report.ready and v3_render_report.job is not None:
                writer.write_json(
                    "render_job_v3.json",
                    v3_render_report.job.model_dump(mode="json"),
                )
                render_job_v3_path = str(writer.root / "render_job_v3.json")

    if cues:
        writer.write_text("subtitles.srt", export_srt(cues))
        writer.write_text("subtitles.vtt", export_vtt(cues))

    qc_report = inspect_delivery_qc(
        edl=edl,
        media_paths=media_paths,
        profile=profile,
        sync_report=sync_report,
        audio_plan=audio_plan,
        text_plan=text_plan,
        motion_plan=motion_plan,
        render_job_report=render_job_report,
    )

    writer.write_json("scene_index.json", scene_index)
    writer.write_json("audio_plan.json", audio_plan)
    writer.write_json("text_plan.json", text_plan)
    writer.write_json("motion_plan.json", motion_plan)
    writer.write_json("qc_report.json", qc_report)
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
            + (["shot_pacing"] if shot_pacing_applied else [])
            + (["beat_sync"] if beat_sync_applied else [])
            + (["color_look"] if color_look_applied else [])
            + (["transition_effects"] if transitions_applied else [])
            if profile is not None
            else ["user_export_configuration"]
        ),
        "profile_settings_pending": (
            (
                ([] if transitions_applied else ["transition_effects"])
                + ([] if color_look_applied else ["color_look"])
                + ([] if beat_sync_applied else ["beat_sync"])
            )
            if profile is not None
            else []
        ),
        "edl_v3_json": edl_v3_path,
        "premiere_v3_xml": v3_xml_path,
        "subtitles_srt": str(writer.root / "subtitles.srt") if cues else None,
        "subtitles_vtt": str(writer.root / "subtitles.vtt") if cues else None,
        "beats_report": (
            str(writer.root / "beats_report.json") if beats_report is not None else None
        ),
        "beat_sync_applied": beat_sync_applied,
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
        "render_job_v3": render_job_v3_path,
        "render_audio_included": render_job_report.get("audio_input_count", 0) > 0,
        "render_music_included": render_job_report.get("audio_status")
        in {"mixed_original_audio_and_music", "music_only"},
        "scene_index": str(writer.root / "scene_index.json"),
        "audio_plan": str(writer.root / "audio_plan.json"),
        "text_plan": str(writer.root / "text_plan.json"),
        "motion_plan": str(writer.root / "motion_plan.json"),
        "qc_report": str(writer.root / "qc_report.json"),
        "qc_status": qc_report["status"],
        "delivery_allowed": qc_report["delivery_allowed"],
        "edl_json": str(writer.root / "edl.json"),
        "sync_report": str(writer.root / "sync_report.json"),
        "sync_status": sync_report["status"],
        "sync_drift_detected": any(
            abs(float(pair.get("drift_ppm", 0.0) or 0.0)) >= 5.0
            for pair in sync_report.get("pairs", ())
            if isinstance(pair, dict)
        ),
        "automatic_timeline_alignment": timeline_aligned,
        "sync_offsets_applied": sync_offsets if timeline_aligned else {},
        "adaptive_route": route_decision.model_dump(mode="json"),
        "creative_memory_applied": creative_memory is not None,
        "license_status": {
            "state": license_decision.state,
            "plan": license_decision.plan,
            "can_start_jobs": license_decision.can_start_jobs,
            "can_export": license_decision.can_export,
            "max_slots": license_decision.max_slots,
            "ai_credits_remaining": license_decision.ai_credits_remaining,
        },
        "edit_preservation": (
            preservation_report.model_dump(mode="json", by_alias=True)
            if preservation_report is not None
            else None
        ),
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
