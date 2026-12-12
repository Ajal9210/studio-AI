"""Headless GUI helper services for licensing, hardware, QC, recovery and V3 export.

This module deliberately avoids importing ``tkinter`` so all logic stays unit-testable.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

from wedding_editor.analysis.edit_preservation import SequenceSnapshot
from wedding_editor.automation import export_project_timeline
from wedding_editor.core.config import AppConfig
from wedding_editor.core.creative_memory import (
    load_creative_memory,
    save_creative_memory,
)
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.timeline_models import TimelineProject
from wedding_editor.gui_render import load_render_job_manifest
from wedding_editor.licensing import (
    LicenseDecision,
    activate_cloud_license,
    clear_cloud_license,
    evaluate_local_license,
    get_or_create_device_id,
)
from wedding_editor.orchestration import resume_auto_job
from wedding_editor.render.capabilities import probe_machine, recommend_execution
from wedding_editor.render.manager import RenderManager
from wedding_editor.updater import build_update_manager, read_signed_manifest

__all__ = [
    "activate_cloud_license_service",
    "apply_or_rollback_update_service",
    "build_capabilities_summary",
    "check_and_stage_update_service",
    "check_job_license_gate",
    "clear_cloud_license_service",
    "enqueue_and_run_render_service",
    "format_license_summary",
    "format_qc_summary",
    "list_render_queue_summary",
    "load_and_export_timeline_v3",
    "load_snapshot_from_file_service",
    "record_creative_feedback_service",
    "resume_job_service",
    "summarize_creative_memory_service",
]

_PROFILE_TO_CAPABILITY: dict[str, str] = {
    "wedding_cinematic": "profile.wedding",
    "commercial_brand": "profile.commercial",
    "product_showcase": "profile.product",
    "social_reels": "profile.social",
    "automotive_dynamic": "profile.automotive",
    "motion_design": "profile.motion",
    "motion_graphics": "profile.motion",
    "event_documentary": "profile.events",
    "custom_flexible": "profile.custom",
    "custom_template": "profile.custom",
}


def activate_cloud_license_service(
    email: str,
    activation_key: str,
    *,
    cloud_url: str | None = None,
    license_dir: Path | None = None,
    device_name: str | None = None,
) -> LicenseDecision:
    """Activate this workstation using email and Studio AI activation key."""
    return activate_cloud_license(
        email,
        activation_key,
        cloud_url=cloud_url,
        license_dir=license_dir,
        device_name=device_name,
    )


def clear_cloud_license_service(*, license_dir: Path | None = None) -> None:
    """Clear the cached cloud activation snapshot for this workstation."""
    clear_cloud_license(license_dir=license_dir)


def check_job_license_gate(
    profile_id: str,
    *,
    license_dir: Path | None = None,
) -> tuple[bool, str]:
    """Return ``(allowed, message)`` before running interactive AI or render jobs."""
    if os.environ.get("STUDIO_AI_SKIP_LICENSE_CHECK") == "1":
        return True, "Tekshiruv muhit o'zgaruvchisi orqali chetlab o'tildi."
    decision = evaluate_local_license(license_dir=license_dir)
    if not decision.can_start_jobs:
        if decision.state == "expired":
            return (
                False,
                "Obuna muddati tugagan. Tayyor loyihalarni ochishingiz mumkin, "
                "ammo yangi AI montaj yoki eksport uchun obunani yangilang.",
            )
        if decision.state == "device_mismatch":
            return (
                False,
                "Litsenziya boshqa qurilmaga bog'langan. Hisobingiz bilan qayta faollashtiring.",
            )
        return (
            False,
            "Studio AI hali faollashtirilmagan. 3 kunlik bepul sinov yoki faollashtirish "
            "kaliti bilan bulut orqali kiring.",
        )
    required_cap = _PROFILE_TO_CAPABILITY.get(profile_id)
    if (
        decision.plan != "owner"
        and required_cap
        and decision.features
        and required_cap not in decision.features
    ):
        return (
            False,
            f"Tanlangan '{profile_id}' profili ({required_cap}) joriy slotlaringizda yoqilmagan. "
            "Kabinetdagi Litsenziyalar bo'limidan tanlang va qayta sinxronlang.",
        )
    return True, "Litsenziya faol."


def format_license_summary(
    *,
    license_dir: Path | None = None,
    token_path: Path | None = None,
    public_keys_path: Path | None = None,
    device_id: str | None = None,
) -> str:
    """Return a concise Uzbek summary of the local signed or cloud entitlement state."""
    resolved_device = device_id or get_or_create_device_id(license_dir)
    decision = evaluate_local_license(
        license_dir=license_dir,
        token_path=token_path,
        public_keys_path=public_keys_path,
        device_id=resolved_device,
    )
    features_text = ", ".join(decision.features) if decision.features else "asosiy"
    account_line = f"Hisob: {decision.account_email}\n" if decision.account_email else ""
    expiry_text = (
        datetime.fromtimestamp(decision.expires_at, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if decision.expires_at
        else "belgilanmagan"
    )
    mode_text = (
        "onlayn tasdiqlangan"
        if decision.online_verified
        else "oflayn grace"
        if decision.reason == "offline_grace_period"
        else "lokal kesh"
        if decision.state == "active"
        else "ulanmagan"
    )
    return (
        f"{account_line}"
        f"Qurilma ID: {resolved_device}\n"
        f"Holat: {decision.state} ({decision.reason}, {mode_text})\n"
        f"Reja: {decision.plan or 'faollashtirilmagan'} | Muddat: {expiry_text}\n"
        f"Slotlar: {decision.max_slots} ({features_text})\n"
        f"AI kreditlari: {decision.ai_credits_remaining} "
        f"(carry-over: {decision.ai_credits_carryover})\n"
        f"Loyihalarni ochish: {'ha' if decision.can_open_projects else 'yoq'} | "
        f"Eksport: {'ha' if decision.can_export else 'cheklangan'}"
    )


def build_capabilities_summary(config: AppConfig, profile_id: str) -> str:
    """Assess local compute/render capabilities for the active creative profile."""
    ffmpeg = config.ffmpeg_exe if config.ffmpeg_exe.is_file() else None
    caps = probe_machine(output_root=config.output_root, ffmpeg_path=ffmpeg)
    rec = recommend_execution(profile_id, caps)
    gpus = ", ".join(gpu.name for gpu in caps.gpus) if caps.gpus else "aniqlanmadi"
    warnings = ", ".join(rec.warnings) if rec.warnings else "yoq"
    return (
        f"Profil: {profile_id} (resurs darajasi: {rec.resource_tier})\n"
        f"CPU: {caps.cpu_logical_cores} yadro | GPU: {gpus}\n"
        f"Render yo'li: {rec.preferred_render_path} | "
        f"Enkoder: {rec.preferred_video_encoder or 'yoq'}\n"
        f"Ogohlantirishlar: {warnings}"
    )


def format_qc_summary(qc_report_path: Path) -> str:
    """Format a saved qc_report.json file into a concise Uzbek inspection block."""
    payload = json.loads(qc_report_path.read_text(encoding="utf-8"))
    checks = ", ".join(payload.get("checks_passed", ())) or "yoq"
    return (
        f"QC holat: {payload.get('status')} | "
        f"Eksportga ruxsat: {'ha' if payload.get('delivery_allowed') else 'yoq'}\n"
        f"Xatolar: {payload.get('error_count', 0)} | "
        f"Ogohlantirishlar: {payload.get('warning_count', 0)}\n"
        f"O'tgan tekshiruvlar: {checks}"
    )


def resume_job_service(
    checkpoint_path: Path,
    index_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
) -> dict[str, Any]:
    """Resume an interrupted job cleanly from headless GUI service layer."""
    report, checkpoint = resume_auto_job(
        checkpoint_path,
        index_path,
        config=config,
        policy=policy,
    )
    return {
        "job_id": str(checkpoint.job_id),
        "job_state": checkpoint.job_state.value,
        "report": report,
    }


def load_and_export_timeline_v3(
    project_json_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    include_fcp7_xml: bool = True,
) -> dict[str, Any]:
    """Validate a TimelineProject JSON file and export normalized EDL V3 + optional XML."""
    if project_json_path.is_symlink():
        raise ValueError("Timeline loyiha fayli symlink bo'lishi mumkin emas.")
    resolved = project_json_path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError("Timeline loyiha fayli topilmadi.")
    if policy.role_of(resolved) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        raise PermissionError("Timeline JSON fayli tasdiqlangan SOURCE yoki OUTPUT ichida emas.")
    if resolved.suffix.casefold() != ".json" or resolved.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("Timeline fayli JSON bo'lishi va 5 MB dan oshmasligi kerak.")
    if not config.source_roots:
        raise ValueError("Timeline V3 eksporti uchun kamida bitta SOURCE ildizi sozlanishi kerak.")
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    project = TimelineProject.model_validate(payload)
    return export_project_timeline(
        project,
        source_root=config.source_roots[0],
        policy=policy,
        include_fcp7_xml=include_fcp7_xml,
    )


def enqueue_and_run_render_service(
    job_json_path: Path,
    *,
    config: AppConfig,
    policy: ProtectionPolicy,
    queue_dir: Path | None = None,
    run_immediately: bool = True,
) -> dict[str, Any]:
    """Validate a RenderJob manifest, submit to RenderManager, and optionally run."""
    job = load_render_job_manifest(job_json_path, policy)
    target_dir = queue_dir or (policy.output_root / "render-queue")
    manager = RenderManager(target_dir, config=config, policy=policy)
    manager.recover_interrupted()
    entry = manager.submit(job)
    if run_immediately:
        entry = manager.run_job(job.job_id)
    return {
        "job_id": entry.job_id,
        "state": entry.state,
        "progress_percent": entry.progress_percent,
        "output_path": entry.output_path,
        "receipt_path": entry.receipt_path,
        "warnings": list(entry.warnings),
        "error": entry.error,
        "queue_dir": str(manager.queue_dir),
    }


def list_render_queue_summary(
    config: AppConfig,
    policy: ProtectionPolicy,
    *,
    queue_dir: Path | None = None,
) -> str:
    """Return a concise Uzbek summary of queued, running, and completed render jobs."""
    target_dir = queue_dir or (policy.output_root / "render-queue")
    state_file = target_dir / "render_queue.json"
    if not state_file.is_file():
        return "Render navbati bo'sh."
    manager = RenderManager(target_dir, config=config, policy=policy)
    entries = manager.list_entries()
    if not entries:
        return "Render navbati bo'sh."
    lines = [
        f"{item.job_id} | {item.state} | {item.progress_percent:.0f}% | {item.preset_id}"
        for item in entries
    ]
    return "\n".join(lines)


def record_creative_feedback_service(
    profile_id: str,
    *,
    suggestion_kind: str,
    accepted: bool,
    project_id: str = "default",
    pacing_delta_seconds: float = 0.0,
    note: str = "",
    memory_path: Path | None = None,
) -> dict[str, Any]:
    """Record accept/reject feedback in HybridCreativeMemory and persist it."""
    memory = load_creative_memory(memory_path)
    profile_mem = memory.record_feedback(
        profile_id=profile_id,
        suggestion_kind=suggestion_kind,
        accepted=accepted,
        project_id=project_id,
        pacing_delta_seconds=pacing_delta_seconds,
        note=note,
    )
    saved_path = save_creative_memory(memory, memory_path)
    return {
        "profile_id": profile_id,
        "accepted_count": profile_mem.accepted_count,
        "rejected_count": profile_mem.rejected_count,
        "pacing_bias_seconds": profile_mem.pacing_bias_seconds,
        "memory_path": str(saved_path),
    }


def summarize_creative_memory_service(memory_path: Path | None = None) -> str:
    """Return concise Uzbek summary of learned Creative Memory state."""
    memory = load_creative_memory(memory_path)
    if not memory.profile_memories:
        return "Creative Memory hali bo'sh. AI montaj tavsiyalari tasdiqlanganda o'rganiladi."
    parts = [
        f"{pid}: +{prof.accepted_count} / -{prof.rejected_count} "
        f"(pacing bias: {prof.pacing_bias_seconds:+.2f}s)"
        for pid, prof in sorted(memory.profile_memories.items())
    ]
    return "Hybrid Creative Memory:\n" + "\n".join(parts)


def load_snapshot_from_file_service(
    snapshot_path: Path,
    *,
    policy: ProtectionPolicy,
) -> SequenceSnapshot:
    """Validate and load a Premiere SequenceSnapshot JSON inside OUTPUT or SOURCE."""
    if snapshot_path.is_symlink():
        raise ValueError("Sequence snapshot fayli symlink bo'lishi mumkin emas.")
    resolved = snapshot_path.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError("Sequence snapshot fayli topilmadi.")
    if policy.role_of(resolved) not in {PathRole.OUTPUT, PathRole.SOURCE}:
        raise PermissionError("Snapshot fayli tasdiqlangan papka ichida emas.")
    payload = json.loads(resolved.read_text(encoding="utf-8"))
    return SequenceSnapshot.model_validate(payload)


def check_and_stage_update_service(
    manifest_ref: str,
    public_keys_path: Path,
    *,
    current_version: str,
    config: AppConfig | None = None,
    staging_root: Path | None = None,
    component_id: str | None = None,
) -> dict[str, Any]:
    """Verify signed release manifest and stage verified update artifacts."""
    manager = build_update_manager(public_keys_path, config=config, staging_root=staging_root)
    signed = read_signed_manifest(manifest_ref, manager)
    plan = manager.check_for_updates(signed, current_version=current_version)
    staged_paths: list[str] = []
    for item in plan.component_updates:
        if component_id is None or item.component_id == component_id:
            staged_paths.append(str(manager.stage_component(item)))
    return {
        "current_version": plan.current_version,
        "target_version": plan.target_version,
        "channel": plan.channel,
        "app_update_available": plan.app_update_available,
        "component_count": len(plan.component_updates),
        "staged_paths": staged_paths,
    }


def apply_or_rollback_update_service(
    public_keys_path: Path,
    *,
    staged_path: Path | None = None,
    target_file: Path | None = None,
    expected_sha256: str | None = None,
    rollback: bool = False,
    config: AppConfig | None = None,
    staging_root: Path | None = None,
) -> dict[str, Any]:
    """Install a staged signed component with backup or roll back the last install."""
    manager = build_update_manager(public_keys_path, config=config, staging_root=staging_root)
    if rollback:
        restored = manager.rollback_last_install()
        return {"action": "rollback", "target_file": str(restored)}
    if staged_path is None or target_file is None or not expected_sha256:
        raise ValueError("O'rnatish uchun staged_path, target_file va expected_sha256 kerak.")
    installed = manager.install_staged_component(
        staged_path,
        target_file=target_file,
        expected_sha256=expected_sha256,
    )
    return {"action": "install", "target_file": str(installed)}

