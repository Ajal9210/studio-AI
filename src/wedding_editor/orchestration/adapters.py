"""Concrete adapters connecting existing deterministic media modules to AI Core.

The adapters operate only on the validated media index, read-only SOURCE media,
and a fresh SafeWriter workspace. They never launch Premiere or render output.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from wedding_editor.analysis import params_from_config
from wedding_editor.analysis.edl_builder import build_edl
from wedding_editor.analysis.media_model import build_media_file
from wedding_editor.analysis.multicam_editor import build_ai_multicam_edit_timeline
from wedding_editor.analysis.quality import score_documents
from wedding_editor.analysis.runner import run_scene_detection
from wedding_editor.analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from wedding_editor.analysis.sync_runner import run_audio_sync
from wedding_editor.analysis.timeline_adapter import project_to_edl_v3
from wedding_editor.analysis.timeline_v3_xml_exporter import build_fcp7_xml_v3
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_profiles import CreativeProfile, load_profile_catalog
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import EDL, EDLSchema
from wedding_editor.core.paths import validate_relative
from wedding_editor.core.policy import PathRole
from wedding_editor.core.safe_io import sha256_file
from wedding_editor.core.source_reader import SourceReader

from .contracts import JobCheckpoint, JobRequest, ModuleSpec, StageResult, StageStatus
from .registry import ModuleRegistry


class AdapterSetupError(ValueError):
    """Raised when the AI Core adapters cannot be safely configured."""


def _verify_index_sources(
    records: list[Any],
    source_root: Path,
    policy: Any,
) -> None:
    """Verify indexed SOURCE paths and any available stat/hash baseline."""
    root = source_root.resolve(strict=True)
    for record in records:
        if not isinstance(record, dict):
            raise AdapterSetupError("Media index contains a non-object file record.")
        try:
            parts = validate_relative(str(record["relative_path"]))
            source_path = root.joinpath(*parts).resolve(strict=True)
            if (
                not source_path.is_file()
                or not source_path.is_relative_to(root)
                or policy.role_of(source_path) is not PathRole.SOURCE
            ):
                raise AdapterSetupError(
                    f"Media index path is outside approved SOURCE: {record['relative_path']}"
                )
            stat = source_path.stat()
        except (KeyError, OSError, TypeError, ValueError) as exc:
            raise AdapterSetupError(
                f"Media index references an unavailable or unsafe source: "
                f"{record.get('relative_path', '<unknown>')}"
            ) from exc
        expected_size = record.get("size_bytes")
        if expected_size is not None and int(expected_size) != stat.st_size:
            raise AdapterSetupError(
                f"Media index is stale; file size changed: {record['relative_path']}"
            )
        expected_mtime = record.get("mtime_ns")
        if expected_mtime is not None and int(expected_mtime) != stat.st_mtime_ns:
            raise AdapterSetupError(
                f"Media index is stale; modification time changed: {record['relative_path']}"
            )
        expected_hash = record.get("sha256")
        if isinstance(expected_hash, str) and expected_hash:
            if sha256_file(source_path) != expected_hash.casefold():
                raise AdapterSetupError(
                    f"Media index SHA-256 does not match SOURCE: {record['relative_path']}"
                )


def restore_default_artifacts(
    *,
    request: JobRequest,
    checkpoint: JobCheckpoint,
    index_path: Path,
    policy: Any,
    writer: Any,
) -> dict[str, Any]:
    """Rebuild deterministic in-memory artifacts from validated job outputs.

    Checkpoints store references and hashes, not Python objects. Recovery
    therefore reloads the original index and only those stage outputs that the
    checkpoint says were completed. Every required artifact must still exist.
    """
    index_file = index_path.resolve(strict=True)
    if policy.role_of(index_file) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise AdapterSetupError("Recovery media index is outside approved paths.")
    try:
        payload = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AdapterSetupError("Recovery media index could not be read.") from exc
    if not isinstance(payload, dict) or payload.get("schema") != "wedding-media-index/1":
        raise AdapterSetupError("Recovery media index schema is unsupported.")
    source_root = Path(str(payload.get("source_root", ""))).resolve(strict=True)
    if source_root != request.source_root.resolve(strict=True):
        raise AdapterSetupError("Recovery media index source root changed.")
    if policy.role_of(source_root) is not PathRole.SOURCE:
        raise AdapterSetupError("Recovery media index source is not approved.")
    records = payload.get("files")
    if not isinstance(records, list) or not records:
        raise AdapterSetupError("Recovery media index has no file records.")
    _verify_index_sources(records, source_root, policy)

    completed = set(checkpoint.completed_stage_ids)
    artifacts: dict[str, Any] = {
        "media_index": payload,
        "source_root": source_root,
    }
    if "media_inventory" in completed:
        videos = [
            record
            for record in records
            if isinstance(record, dict)
            and str(record.get("extension", "")).casefold()
            in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}
        ]
        if not videos:
            raise AdapterSetupError("Recovery media inventory contains no supported videos.")
        media_files = [build_media_file(record) for record in videos]
        artifacts["video_records"] = videos
        artifacts["media_files"] = media_files

    if "scene_detection" in completed or "quality_scoring" in completed:
        shots_path = writer.path("shots.json")
        try:
            shots_payload = json.loads(shots_path.read_text(encoding="utf-8"))
            if (
                not isinstance(shots_payload, dict)
                or shots_payload.get("schema") != SHOTS_SCHEMA
                or not isinstance(shots_payload.get("media"), list)
            ):
                raise AdapterSetupError("Recovery shots artifact has an unsupported schema.")
            documents = tuple(
                ShotsDocument.model_validate(item) for item in shots_payload["media"]
            )
            for document in documents:
                document.validate_invariants()
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise AdapterSetupError("Recovery shots artifact is missing or invalid.") from exc
        artifacts["scene_detection"] = shots_payload
        artifacts["shots_documents"] = documents

    if "quality_scoring" in completed:
        quality_path = writer.path("quality_report.json")
        try:
            quality = json.loads(quality_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterSetupError("Recovery quality report is missing or invalid.") from exc
        if not isinstance(quality, dict) or not isinstance(
            quality.get("selected_shot_ids"), list
        ):
            raise AdapterSetupError("Recovery quality report has an unsupported schema.")
        artifacts["quality_report"] = quality

    if "camera_sync" in completed:
        try:
            sync_report = json.loads(
                writer.path("sync_report.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterSetupError("Recovery sync report is missing or invalid.") from exc
        if not isinstance(sync_report, dict):
            raise AdapterSetupError("Recovery sync report must be a JSON object.")
        artifacts["sync_report"] = sync_report

    if "creative_director" in completed:
        try:
            plan = json.loads(writer.path("creative_plan.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterSetupError("Recovery creative plan is missing or invalid.") from exc
        if not isinstance(plan, dict):
            raise AdapterSetupError("Recovery creative plan must be a JSON object.")
        artifacts["creative_plan"] = plan

    if "editing_engine" in completed:
        try:
            edl = EDL.model_validate_json(
                writer.path("edl.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            raise AdapterSetupError("Recovery EDL is missing or invalid.") from exc
        editing_result = next(
            (result for result in checkpoint.stage_results if result.module_id == "editing_engine"),
            None,
        )
        if editing_result is None:
            raise AdapterSetupError("Recovery checkpoint has no editing-engine stage result.")
        xml_refs = [
            reference
            for reference in editing_result.output_refs
            if reference.startswith("premiere/") and reference.endswith(".xml")
        ]
        if not xml_refs:
            raise AdapterSetupError("Recovery editing stage has no Premiere XML reference.")
        for reference in xml_refs:
            if not writer.path(reference).is_file():
                raise AdapterSetupError(f"Recovery Premiere XML is missing: {reference}")
        source_xml = next(
            (reference for reference in xml_refs if "Multicam_Source" in reference),
            None,
        )
        premiere_xml = next(
            (reference for reference in xml_refs if reference != source_xml),
            None,
        )
        artifacts["edl"] = edl
        artifacts["premiere_xml"] = premiere_xml
        artifacts["source_timeline_xml"] = source_xml
        artifacts["multicamera_source_timeline_exported"] = source_xml is not None
        artifacts["ai_edit_cut_applied"] = source_xml is not None
        artifacts["timeline_mode"] = (
            "ai_multicam_cut_with_source_sequence"
            if source_xml is not None
            else "single_track_sequential"
        )
        camera_cut_path = writer.path("camera_cut_decisions.json")
        if camera_cut_path.is_file():
            try:
                artifacts["camera_cut_report"] = json.loads(
                    camera_cut_path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError) as exc:
                raise AdapterSetupError("Recovery camera-cut report is invalid.") from exc
        else:
            artifacts["camera_cut_report"] = None

    if "audio_engine" in completed:
        try:
            audio_plan = json.loads(writer.path("audio_plan.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterSetupError("Recovery audio plan is missing or invalid.") from exc
        artifacts["audio_plan"] = audio_plan

    if "quality_inspector" in completed:
        try:
            inspection = json.loads(
                writer.path("quality_inspection.json").read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as exc:
            raise AdapterSetupError("Recovery quality inspection is missing or invalid.") from exc
        artifacts["quality_inspection"] = inspection

    return artifacts


def create_default_registry(
    *,
    config: AppConfig,
    index_path: Path,
    implementation_version: str = "1.1.0",
) -> ModuleRegistry:
    """Build the concrete registry for the currently implemented local pipeline.

    The executable chain is media inventory, scene detection, camera sync,
    quality scoring, creative direction and EDL assembly. Model-backed creative
    generation, captions, motion graphics and Premiere application are not
    registered as fake implementations.
    """
    index_file = index_path.resolve(strict=True)
    catalog = load_profile_catalog()
    profile_cache: dict[str, CreativeProfile] = {}

    def profile_for(context: Any) -> CreativeProfile:
        profile_id = context.request.profile_id
        if profile_id not in profile_cache:
            profile_cache[profile_id] = catalog.get(profile_id)
        return profile_cache[profile_id]

    def index_payload(context: Any) -> dict[str, Any]:
        cached = context.artifacts.get("media_index")
        if cached is not None:
            return cached
        if context.policy.role_of(index_file) not in {PathRole.SOURCE, PathRole.OUTPUT}:
            raise AdapterSetupError("Media index must be inside approved SOURCE or OUTPUT.")
        try:
            payload = json.loads(index_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise MediaError("Media index JSON could not be read.", hint=str(exc)) from exc
        if not isinstance(payload, dict) or payload.get("schema") != "wedding-media-index/1":
            raise MediaError("Unsupported media index schema.")
        source_root = Path(str(payload.get("source_root", ""))).resolve(strict=True)
        if source_root != context.request.source_root.resolve(strict=True):
            raise MediaError("Media index source_root does not match the AI Core job source.")
        if context.policy.role_of(source_root) is not PathRole.SOURCE:
            raise MediaError("Media index source_root is not an approved SOURCE.")
        records = payload.get("files")
        if not isinstance(records, list) or not records:
            raise MediaError("Media index has no indexed files.")
        _verify_index_sources(records, source_root, context.policy)
        context.artifacts["media_index"] = payload
        context.artifacts["source_root"] = source_root
        return payload

    def media_inventory(context: Any) -> StageResult:
        payload = index_payload(context)
        records = payload["files"]
        videos = [
            record for record in records
            if isinstance(record, dict)
            and str(record.get("extension", "")).casefold()
            in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}
        ]
        if not videos:
            raise MediaError("No supported video files in the media index.")
        media = [build_media_file(record) for record in videos]
        ids = [item.id for item in media]
        if len(ids) != len(set(ids)):
            raise MediaError("Media index contains duplicate video IDs.")
        context.artifacts["video_records"] = videos
        context.artifacts["media_files"] = media
        context.writer.write_json(
            "media_inventory.json",
            {
                "schema": "studio-ai-media-inventory/1",
                "source_root": str(context.request.source_root),
                "media_count": len(media),
                "media": [
                    {
                        "media_id": item.id,
                        "relative_path": item.path,
                        "camera": item.camera,
                        "duration_frames": item.duration_frames,
                        "fps_num": item.fps_num,
                        "fps_den": item.fps_den,
                        "width": item.width,
                        "height": item.height,
                    }
                    for item in media
                ],
                "source_policy": "read_only",
            },
        )
        return StageResult(
            module_id="media_inventory",
            status=StageStatus.COMPLETED,
            output_refs=("media_inventory.json",),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def scene_detection(context: Any) -> StageResult:
        result = run_scene_detection(
            index_file,
            policy=context.policy,
            writer=context.writer,
            params=params_from_config(config.analysis),
            limit=context.request.options.get("limit"),
        )
        if result.get("failed"):
            raise MediaError(
                "Scene detection failed for one or more indexed media files.",
                hint=json.dumps(result["failed"], ensure_ascii=False),
            )
        if not result.get("completed"):
            raise MediaError("Scene detection produced no completed media documents.")
        context.artifacts["scene_detection"] = result
        return StageResult(
            module_id="scene_detection",
            status=StageStatus.COMPLETED,
            input_refs=("media_inventory.json",),
            output_refs=("shots.json",),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def camera_sync(context: Any) -> StageResult:
        profile = profile_for(context)
        if "camera_sync" not in profile.analysis_modules:
            skipped_report = {
                "schema": "studio-ai-multicam-sync/2",
                "status": "skipped_by_profile",
                "reason": "Camera synchronization is disabled by this creative profile.",
                "source_policy": "read_only",
                "timeline_alignment_applied": False,
            }
            context.artifacts["sync_report"] = skipped_report
            context.writer.write_json("sync_report.json", skipped_report)
            return StageResult(
                module_id="camera_sync",
                status=StageStatus.SKIPPED,
                warnings=("Camera synchronization is disabled by this creative profile.",),
                implementation_version=implementation_version,
            )
        sync_export = config.export.model_copy(
            update={
                "sequence_fps_num": profile.fps_num,
                "sequence_fps_den": profile.fps_den,
                "width": profile.width,
                "height": profile.height,
            }
        )
        sync_config = config.model_copy(update={"export": sync_export})
        report = run_audio_sync(
            context.artifacts["video_records"],
            source_root=context.artifacts["source_root"],
            config=sync_config,
            policy=context.policy,
            writer=context.writer,
        )
        context.artifacts["sync_report"] = report
        status = (
            StageStatus.COMPLETED
            if report.get("status") in {"synchronized", "not_applicable"}
            else StageStatus.WARNING
        )
        warnings = () if status is StageStatus.COMPLETED else (
            str(report.get("reason") or "Synchronization requires manual review."),
        )
        return StageResult(
            module_id="camera_sync",
            status=status,
            input_refs=("media_inventory.json",),
            output_refs=("sync_report.json",),
            warnings=warnings,
            confidence=1.0 if report.get("status") == "synchronized" else None,
            implementation_version=implementation_version,
        )

    def quality_scoring(context: Any) -> StageResult:
        payload = json.loads(context.writer.path("shots.json").read_text(encoding="utf-8"))
        if payload.get("schema") != SHOTS_SCHEMA or not isinstance(payload.get("media"), list):
            raise MediaError("Scene detector output has an unsupported shots schema.")
        documents = tuple(ShotsDocument.model_validate(item) for item in payload["media"])
        for document in documents:
            document.validate_invariants()
        record_by_id = {str(item["id"]): item for item in context.artifacts["video_records"]}
        media_paths: dict[str, Path] = {}
        for document in documents:
            record = record_by_id.get(document.media_id)
            if record is None:
                raise MediaError(f"Media record missing for shot document: {document.media_id}")
            media = build_media_file(record)
            path = (context.artifacts["source_root"] / media.path).resolve(strict=True)
            if context.policy.role_of(path) is not PathRole.SOURCE or not path.is_file():
                raise MediaError(f"Quality scorer refused non-SOURCE media: {media.path}")
            media_paths[document.media_id] = path
        report = score_documents(
            documents,
            media_paths,
            policy=context.policy,
            reader=SourceReader(context.policy),
            profile=profile_for(context),
        )
        context.writer.write_json("quality_report.json", report)
        context.artifacts["shots_documents"] = documents
        context.artifacts["quality_report"] = report
        return StageResult(
            module_id="quality_scoring",
            status=StageStatus.COMPLETED,
            input_refs=("shots.json",),
            output_refs=("quality_report.json",),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def creative_director(context: Any) -> StageResult:
        profile = profile_for(context)
        quality = context.artifacts["quality_report"]
        plan = {
            "schema": "studio-ai-creative-plan/1",
            "profile_id": profile.profile_id,
            "project_type": profile.project_type,
            "sequence": {
                "width": profile.width,
                "height": profile.height,
                "fps_num": profile.fps_num,
                "fps_den": profile.fps_den,
                "aspect_ratio": profile.aspect_ratio,
            },
            "shot_pacing": {
                "minimum_seconds": profile.shot_min_seconds,
                "maximum_seconds": profile.shot_max_seconds,
                "cut_on": profile.cut_on,
                "transition": profile.transition,
                "transition_frames": profile.transition_frames,
            },
            "quality_selected_shot_ids": quality["selected_shot_ids"],
            "automation_scope": "deterministic_profile_rules",
            "model_backed_creative_direction": "not_implemented",
            "human_review_required": True,
        }
        context.writer.write_json("creative_plan.json", plan)
        context.artifacts["creative_plan"] = plan
        return StageResult(
            module_id="creative_director",
            status=StageStatus.COMPLETED,
            input_refs=("quality_report.json",),
            output_refs=("creative_plan.json",),
            warnings=(
                "Creative plan uses profile rules; generative AI direction is not connected yet.",
            ),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def editing_engine(context: Any) -> StageResult:
        profile = profile_for(context)
        sequence = EDLSchema(
            sequence_fps_num=profile.fps_num,
            sequence_fps_den=profile.fps_den,
            width=profile.width,
            height=profile.height,
            audio_rate=config.export.audio_rate,
        )
        edl = build_edl(
            context.artifacts["shots_documents"],
            selected_shot_ids=context.artifacts["quality_report"]["selected_shot_ids"],
            sequence=sequence,
        )
        context.writer.write_json("edl.json", edl.model_dump(mode="json"))

        sync_report = context.artifacts.get("sync_report", {})
        sync_status = sync_report.get("status")
        timeline_mode = "single_track_sequential"
        xml_reference = "premiere/StudioAI_Timeline.xml"
        xml_text: str

        if sync_status == "synchronized":
            # Build both a synchronized source-camera sequence and a compact
            # best-angle cut. The cut uses deterministic quality scores only.
            from wedding_editor.automation import _multicam_project_from_sync_report

            sync_export = config.export.model_copy(
                update={
                    "sequence_fps_num": profile.fps_num,
                    "sequence_fps_den": profile.fps_den,
                    "width": profile.width,
                    "height": profile.height,
                }
            )
            sync_config = config.model_copy(update={"export": sync_export})
            project = _multicam_project_from_sync_report(
                context.artifacts["video_records"],
                sync_report,
                config=sync_config,
                profile_id=profile.profile_id,
                project_name=f"Studio AI {profile.profile_id}",
            )
            source_timeline = project_to_edl_v3(project)
            media_paths: dict[str, Path] = {}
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
                        "audio_streams": [
                            stream.model_dump(mode="json")
                            for stream in asset.audio_streams
                        ],
                    }
                    for asset in project.media
                ],
            }
            source_root = context.artifacts["source_root"].resolve(strict=True)
            for asset in project.media:
                relative = Path(asset.media_ref)
                if relative.is_absolute() or relative.drive or ".." in relative.parts:
                    raise MediaError(
                        f"Unsafe multicamera media reference: {asset.media_ref}"
                    )
                source_path = (source_root / relative).resolve(strict=True)
                if (
                    not source_path.is_file()
                    or not source_path.is_relative_to(source_root)
                    or context.policy.role_of(source_path) is not PathRole.SOURCE
                ):
                    raise MediaError(
                        f"Multicamera source is outside approved SOURCE: {asset.media_ref}"
                    )
                media_paths[asset.media_id] = source_path

            source_xml = build_fcp7_xml_v3(
                source_timeline,
                media_paths,
                media_manifest=media_manifest,
                sequence_name=f"Studio AI {profile.profile_id} - Multicam Source",
            )
            ai_edit_timeline, camera_cut_report = build_ai_multicam_edit_timeline(
                context.artifacts["shots_documents"],
                context.artifacts["quality_report"],
                sync_report,
                context.artifacts["video_records"],
                profile=profile,
                audio_sample_rate=config.export.audio_rate,
            )
            ai_edit_xml = build_fcp7_xml_v3(
                ai_edit_timeline,
                media_paths,
                media_manifest=media_manifest,
                sequence_name=f"Studio AI {profile.profile_id} - AI Camera Cut",
            )
            context.writer.write_json(
                "source_timeline_v3.json",
                source_timeline.model_dump(mode="json"),
            )
            context.writer.write_json(
                "edl_v3.json",
                ai_edit_timeline.model_dump(mode="json"),
            )
            context.writer.write_json("media_manifest.json", media_manifest)
            context.writer.write_json("camera_cut_decisions.json", camera_cut_report)
            source_xml_reference = "premiere/StudioAI_Multicam_Source_Timeline.xml"
            xml_reference = "premiere/StudioAI_AI_Edit_Timeline.xml"
            context.writer.write_text(source_xml_reference, source_xml)
            xml_text = ai_edit_xml
            timeline_mode = "ai_multicam_cut_with_source_sequence"
            context.artifacts["timeline_v3"] = ai_edit_timeline
            context.artifacts["source_timeline_v3"] = source_timeline
            context.artifacts["source_timeline_xml"] = source_xml_reference
            context.artifacts["multicamera_source_timeline_exported"] = True
            context.artifacts["ai_edit_cut_applied"] = True
            context.artifacts["camera_cut_report"] = camera_cut_report
        else:
            # No verified sync graph: keep the conservative sequential edit.
            from wedding_editor.analysis.xml_exporter import build_fcp7_xml

            records_by_id = {
                str(record["id"]): record for record in context.artifacts["video_records"]
            }
            media_paths = {}
            media_durations = {}
            media_by_id = {
                candidate.id: candidate for candidate in context.artifacts["media_files"]
            }
            for item in edl.items:
                media = media_by_id.get(item.media_id)
                record = records_by_id.get(item.media_id)
                if media is None or record is None or media.duration_frames is None:
                    raise MediaError(
                        f"Cannot export timeline without complete media metadata: {item.media_id}"
                    )
                source_path = (
                    context.artifacts["source_root"] / media.path
                ).resolve(strict=True)
                if (
                    context.policy.role_of(source_path) is not PathRole.SOURCE
                    or not source_path.is_file()
                    or not source_path.is_relative_to(context.artifacts["source_root"])
                ):
                    raise MediaError(
                        f"Premiere XML export refused unsafe source path: {media.path}"
                    )
                media_paths[item.media_id] = source_path
                media_durations[item.media_id] = media.duration_frames

            xml_text = build_fcp7_xml(
                edl,
                media_paths,
                media_durations=media_durations,
                sequence_name=f"Studio AI {profile.profile_id}",
            )
            source_xml_reference = None
            context.artifacts["multicamera_source_timeline_exported"] = False
            context.artifacts["ai_edit_cut_applied"] = False
            context.artifacts["camera_cut_report"] = None

        context.writer.write_text(xml_reference, xml_text)
        context.artifacts["premiere_xml"] = xml_reference
        context.artifacts["timeline_mode"] = timeline_mode
        context.artifacts["edl"] = edl
        if timeline_mode == "ai_multicam_cut_with_source_sequence":
            if source_xml_reference is None:
                raise MediaError("Synchronized source-camera XML was not created.")
            output_refs = (
                "edl.json",
                "edl_v3.json",
                "source_timeline_v3.json",
                "media_manifest.json",
                "camera_cut_decisions.json",
                xml_reference,
                source_xml_reference,
            )
        else:
            output_refs = ("edl.json", xml_reference)
        return StageResult(
            module_id="editing_engine",
            status=StageStatus.COMPLETED,
            input_refs=(
                "shots.json",
                "quality_report.json",
                "creative_plan.json",
                "sync_report.json",
            ),
            output_refs=output_refs,
            warnings=(
                (
                    "AI camera cut uses deterministic visual-quality scores, not semantic "
                    "story understanding. The synchronized source sequence retains camera "
                    "audio; the AI cut is video-only. Premiere import requires confirmation.",
                )
                if timeline_mode == "ai_multicam_cut_with_source_sequence"
                else (
                    "No verified synchronized multicamera graph was available; "
                    "a sequential single-track edit was exported for review.",
                )
            ),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def audio_engine(context: Any) -> StageResult:
        payload = index_payload(context)
        audio_extensions = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
        original_audio = []
        music_candidates = []
        for record in payload["files"]:
            if not isinstance(record, dict):
                continue
            streams = record.get("streams", [])
            if not isinstance(streams, list):
                continue
            audio_streams = [
                {
                    "stream_index": index,
                    "codec_name": stream.get("codec_name"),
                    "sample_rate": stream.get("sample_rate"),
                    "channels": stream.get("channels"),
                    "duration": stream.get("duration"),
                }
                for index, stream in enumerate(streams)
                if isinstance(stream, dict) and stream.get("codec_type") == "audio"
            ]
            if not audio_streams:
                continue
            extension = str(record.get("extension", "")).casefold()
            item = {
                "media_id": str(record.get("id", "")),
                "relative_path": str(record.get("relative_path", "")),
                "extension": extension,
                "duration_seconds": record.get("duration_seconds"),
                "streams": audio_streams,
            }
            if extension in audio_extensions:
                duration = record.get("duration_seconds")
                if (
                    isinstance(duration, (int, float))
                    and not isinstance(duration, bool)
                    and math.isfinite(float(duration))
                    and float(duration) > 0
                ):
                    music_candidates.append(item)
            elif extension in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}:
                original_audio.append(item)
        music_candidates.sort(
            key=lambda item: float(item["duration_seconds"] or 0.0),
            reverse=True,
        )
        plan = {
            "schema": "studio-ai-audio-plan/1",
            "original_audio_sources": original_audio,
            "music_candidates": music_candidates,
            "music_selection": "pending_human_review",
            "mixing": "not_started",
            "mastering": "not_started",
            "rendering": "delegated_to_premiere_or_media_encoder",
            "source_policy": "read_only",
        }
        context.writer.write_json("audio_plan.json", plan)
        context.artifacts["audio_plan"] = plan
        return StageResult(
            module_id="audio_engine",
            status=StageStatus.COMPLETED,
            input_refs=("media_inventory.json",),
            output_refs=("audio_plan.json",),
            warnings=(
                "Audio inventory and planning are integrated; automatic mixing and mastering",
                "are not.",
            ),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    def quality_inspector(context: Any) -> StageResult:
        edl = context.artifacts["edl"]
        quality = context.artifacts["quality_report"]
        xml_reference = context.artifacts.get("premiere_xml")
        source_xml_reference = context.artifacts.get("source_timeline_xml")
        xml_valid = False
        video_track_count = 0
        ai_edit_clip_count = 0
        ai_edit_audio_track_count = 0
        ai_edit_audio_clip_count = 0
        if isinstance(xml_reference, str):
            xml_path = context.writer.path(xml_reference)
            try:
                xml_root = ET.parse(xml_path).getroot()
                sequence_node = xml_root.find("./sequence")
                xml_valid = xml_root.tag == "xmeml" and sequence_node is not None
                if sequence_node is not None:
                    video_track_count = len(
                        sequence_node.findall("./media/video/track")
                    )
                    ai_edit_clip_count = len(
                        sequence_node.findall("./media/video/track/clipitem")
                    )
                    ai_edit_audio_track_count = len(
                        sequence_node.findall("./media/audio/track")
                    )
                    ai_edit_audio_clip_count = len(
                        sequence_node.findall("./media/audio/track/clipitem")
                    )
            except (ET.ParseError, OSError):
                xml_valid = False

        source_xml_valid = False
        source_video_track_count = 0
        if isinstance(source_xml_reference, str):
            source_xml_path = context.writer.path(source_xml_reference)
            try:
                source_root = ET.parse(source_xml_path).getroot()
                source_sequence = source_root.find("./sequence")
                source_xml_valid = (
                    source_root.tag == "xmeml" and source_sequence is not None
                )
                if source_sequence is not None:
                    source_video_track_count = len(
                        source_sequence.findall("./media/video/track")
                    )
            except (ET.ParseError, OSError):
                source_xml_valid = False

        sync_report = context.artifacts.get("sync_report", {})
        sync_status = sync_report.get("status", "not_run")
        multicamera_exported = bool(
            context.artifacts.get("multicamera_source_timeline_exported", False)
        )
        ai_edit_cut_applied = bool(context.artifacts.get("ai_edit_cut_applied", False))
        multicamera_valid = (
            sync_status != "synchronized"
            or (
                multicamera_exported
                and source_xml_valid
                and source_video_track_count >= 2
            )
        )
        ai_edit_valid = (
            sync_status != "synchronized"
            or (ai_edit_cut_applied and xml_valid and ai_edit_clip_count > 0)
        )
        camera_cut_report = context.artifacts.get("camera_cut_report") or {}
        audio_expected = bool(camera_cut_report.get("audio_included", False))
        expected_audio_clip_count = int(camera_cut_report.get("audio_clip_count", 0))
        ai_edit_audio_valid = (
            not audio_expected
            or (
                ai_edit_audio_track_count == 1
                and expected_audio_clip_count > 0
                and ai_edit_audio_clip_count == expected_audio_clip_count
            )
        )
        checks = {
            "edl_has_timeline_items": bool(edl.items),
            "quality_has_selected_shots": bool(quality.get("selected_shot_ids")),
            "premiere_xml_is_valid_fcp7": xml_valid,
            "synchronized_source_timeline_has_multiple_video_tracks": multicamera_valid,
            "synchronized_ai_camera_cut_has_clips": ai_edit_valid,
            "ai_edit_reference_audio_matches_video_cuts": ai_edit_audio_valid,
            "premiere_xml_not_silently_applied": True,
            "source_policy_read_only": context.policy.role_of(context.request.source_root)
            is PathRole.SOURCE,
        }
        if not all(checks.values()):
            failed = [name for name, passed in checks.items() if not passed]
            raise MediaError("AI Core quality inspection failed: " + ", ".join(failed))
        warnings = []
        if not multicamera_exported:
            warnings.append(
                "No verified synchronized multicamera source layout was exported; "
                "the current Premiere XML is a sequential single-track edit."
            )
        elif not ai_edit_cut_applied:
            warnings.append(
                "Synchronized source sequence is ready, but no AI camera cut was applied."
            )
        else:
            warnings.append(
                "Camera angle selection uses deterministic visual-quality scores, not "
                "semantic event/story understanding. The AI cut retains reference-camera "
                "original audio only when the indexed stream timing is fully supported; "
                "music selection, mixing and mastering remain manual."
            )
        if sync_status not in {"synchronized", "not_applicable", "skipped_by_profile"}:
            warnings.append("Camera synchronization requires human review.")
        report = {
            "schema": "studio-ai-quality-inspection/1",
            "status": "ready_for_review" if not warnings else "review_required",
            "checks": checks,
            "timeline_item_count": len(edl.items),
            "selected_shot_count": len(quality.get("selected_shot_ids", [])),
            "premiere_xml": xml_reference if xml_valid else None,
            "source_timeline_xml": (
                source_xml_reference if source_xml_valid else None
            ),
            "video_track_count": video_track_count,
            "source_video_track_count": source_video_track_count,
            "ai_edit_clip_count": ai_edit_clip_count,
            "ai_edit_audio_track_count": ai_edit_audio_track_count,
            "ai_edit_audio_clip_count": ai_edit_audio_clip_count,
            "ai_edit_audio_included": bool(camera_cut_report.get("audio_included", False)),
            "ai_edit_audio_policy": camera_cut_report.get("audio_policy"),
            "sync_status": sync_status,
            "timeline_mode": context.artifacts.get(
                "timeline_mode", "single_track_sequential"
            ),
            "multicamera_source_timeline_exported": multicamera_exported,
            "ai_edit_cut_applied": ai_edit_cut_applied,
            "camera_angle_selection_method": camera_cut_report.get(
                "method", "sequential_edl"
            ),
            "camera_angle_switch_count": camera_cut_report.get(
                "camera_switch_count", 0
            ),
            "premiere_import_applied": False,
            "premiere_project_modified": False,
            "source_media_modified": False,
            "human_review_required": True,
        }
        context.writer.write_json("quality_inspection.json", report)
        context.artifacts["quality_inspection"] = report
        inspection_inputs = [
            "edl.json",
            "quality_report.json",
            "audio_plan.json",
            "sync_report.json",
        ]
        if isinstance(xml_reference, str):
            inspection_inputs.append(xml_reference)
        if isinstance(source_xml_reference, str):
            inspection_inputs.append(source_xml_reference)
        if camera_cut_report:
            inspection_inputs.append("camera_cut_decisions.json")
        return StageResult(
            module_id="quality_inspector",
            status=StageStatus.COMPLETED,
            input_refs=tuple(inspection_inputs),
            output_refs=("quality_inspection.json",),
            warnings=tuple(warnings),
            confidence=1.0,
            implementation_version=implementation_version,
        )

    registry = ModuleRegistry()
    registry.register(
        ModuleSpec(module_id="media_inventory", implementation_version=implementation_version),
        media_inventory,
    )
    registry.register(
        ModuleSpec(
            module_id="scene_detection",
            implementation_version=implementation_version,
            dependencies=("media_inventory",),
        ),
        scene_detection,
    )
    registry.register(
        ModuleSpec(
            module_id="camera_sync",
            implementation_version=implementation_version,
            dependencies=("media_inventory",),
            required=False,
        ),
        camera_sync,
    )
    registry.register(
        ModuleSpec(
            module_id="quality_scoring",
            implementation_version=implementation_version,
            dependencies=("scene_detection",),
        ),
        quality_scoring,
    )
    registry.register(
        ModuleSpec(
            module_id="creative_director",
            implementation_version=implementation_version,
            dependencies=("quality_scoring",),
        ),
        creative_director,
    )
    registry.register(
        ModuleSpec(
            module_id="editing_engine",
            implementation_version=implementation_version,
            dependencies=("creative_director",),
        ),
        editing_engine,
    )
    registry.register(
        ModuleSpec(
            module_id="audio_engine",
            implementation_version=implementation_version,
            dependencies=("editing_engine",),
        ),
        audio_engine,
    )
    registry.register(
        ModuleSpec(
            module_id="quality_inspector",
            implementation_version=implementation_version,
            dependencies=("audio_engine",),
        ),
        quality_inspector,
    )
    return registry
