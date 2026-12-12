"""Phase 6 AI Quality Inspector: structural, media, sync, audio, text & motion QC."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.creative_profiles import CreativeProfile
from wedding_editor.core.models import EDL


class QCIssue(BaseModel):
    """Single actionable diagnostic issue detected during preflight/postflight QC."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    severity: Literal["error", "warning", "info"]
    message: str = Field(min_length=1, max_length=300)
    repair_suggestion: str | None = None
    repaired: bool = False


class QCReport(BaseModel):
    """Schema-versioned quality inspection summary blocking invalid deliveries."""

    schema_name: Literal["ai-editor-qc-report/1"] = Field(
        default="ai-editor-qc-report/1",
        alias="schema",
    )
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    profile_id: str | None = None
    status: Literal["passed", "passed_with_warnings", "blocked"]
    delivery_allowed: bool
    error_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    repaired_count: int = Field(ge=0)
    checks_passed: tuple[str, ...]
    issues: tuple[QCIssue, ...]
    source_policy: Literal["read_only"] = "read_only"


def inspect_delivery_qc(
    *,
    edl: EDL,
    media_paths: Mapping[str, str | Path],
    profile: CreativeProfile | None = None,
    sync_report: Mapping[str, Any] | None = None,
    audio_plan: Mapping[str, Any] | None = None,
    text_plan: Mapping[str, Any] | None = None,
    motion_plan: Mapping[str, Any] | None = None,
    render_job_report: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run deterministic structural, media, sync, audio, text and motion QC checks."""
    issues: list[QCIssue] = []
    checks_passed: list[str] = []

    # 1. Timeline continuity & duration
    if not edl.items or edl.total_frames <= 0:
        issues.append(
            QCIssue(
                code="empty_timeline",
                severity="error",
                message="EDL ichida birorta ham montaj klipi mavjud emas.",
                repair_suggestion="Kamida bitta yaroqli kadr tanlang.",
            )
        )
    else:
        checks_passed.append("timeline_continuity")

    # 2. Referenced media existence
    missing_media: list[str] = []
    for item in edl.items:
        raw_path = media_paths.get(item.media_id)
        if raw_path is None or not Path(raw_path).is_file():
            missing_media.append(item.media_id)
    if missing_media:
        joined = ", ".join(sorted(set(missing_media)))
        issues.append(
            QCIssue(
                code="missing_media",
                severity="error",
                message=f"Quyidagi media fayllar topilmadi: {joined}",
                repair_suggestion="Manba papkani tekshiring va media indexni yangilang.",
            )
        )
    else:
        checks_passed.append("media_references")

    # 3. Profile sequence format check
    if profile is not None:
        if (
            edl.sequence.width != profile.width
            or edl.sequence.height != profile.height
            or edl.sequence.sequence_fps_num != profile.fps_num
            or edl.sequence.sequence_fps_den != profile.fps_den
        ):
            issues.append(
                QCIssue(
                    code="profile_format_mismatch",
                    severity="error",
                    message="Sequence o'lchami yoki FPS tanlangan ijodiy profilga mos emas.",
                    repair_suggestion="Profil parametrlariga mos EDL qayta yarating.",
                )
            )
        else:
            checks_passed.append("profile_format")

    # 4. Sync review status
    if sync_report is not None:
        sync_status = sync_report.get("status")
        if sync_status == "review_required":
            issues.append(
                QCIssue(
                    code="sync_review_required",
                    severity="warning",
                    message="Ayrim kameralar sinxronizatsiyasi past ishonchlilik bilan aniqlandi.",
                    repair_suggestion="Premiere ichida audio waveform orqali tekshiring.",
                )
            )
        else:
            checks_passed.append("sync_status")

    # 5. Audio loudness & clipping
    if audio_plan is not None:
        measurement = audio_plan.get("loudness_measurement")
        if isinstance(measurement, Mapping):
            clipping = int(measurement.get("clipping_samples", 0))
            peak_ok = bool(measurement.get("peak_ok", True))
            if clipping > 0 or not peak_ok:
                issues.append(
                    QCIssue(
                        code="audio_peak_warning",
                        severity="warning",
                        message=f"Audio pik/klipping aniqlandi (clipping_samples={clipping}).",
                        repair_suggestion="Limiter yoki -1.0 dBFS peak normallashtirish qo'llang.",
                    )
                )
            else:
                checks_passed.append("audio_loudness_and_peak")
        else:
            checks_passed.append("audio_plan_present")

    # 6. Subtitles / text validation
    if text_plan is not None:
        validation = text_plan.get("validation")
        if isinstance(validation, Mapping):
            overlaps = validation.get("overlap_errors") or ()
            overflows = validation.get("overflow_warnings") or ()
            if overlaps:
                issues.append(
                    QCIssue(
                        code="subtitle_overlap",
                        severity="error",
                        message="Subtitr vaqt oralig'ida ustma-ust tushish xatosi bor.",
                        repair_suggestion="Subtitr cue vaqtlarini ajrating.",
                    )
                )
            elif overflows:
                issues.append(
                    QCIssue(
                        code="subtitle_overflow",
                        severity="warning",
                        message="Ayrim subtitr satrlari tavsiya etilgan uzunlikdan oshgan.",
                        repair_suggestion="Matnni ikki qisqa satrga bo'ling.",
                    )
                )
            else:
                checks_passed.append("subtitle_validation")

    # 7. Motion layers safe-area bounds
    if motion_plan is not None:
        layers = motion_plan.get("layers") or ()
        out_of_bounds = False
        for layer in layers:
            if not isinstance(layer, Mapping):
                continue
            for kf in layer.get("keyframes", ()):
                if not isinstance(kf, Mapping):
                    continue
                x = float(kf.get("x", 0.5))
                y = float(kf.get("y", 0.5))
                if not (0.04 <= x <= 0.96 and 0.04 <= y <= 0.96):
                    out_of_bounds = True
        if out_of_bounds:
            issues.append(
                QCIssue(
                    code="motion_safe_area",
                    severity="warning",
                    message="Motion qatlamlari safe-area chegarasiga juda yaqin joylashgan.",
                    repair_suggestion="5% safe-area ichiga suring.",
                )
            )
        else:
            checks_passed.append("motion_safe_area")

    # 8. Render readiness (when profile selected)
    if profile is not None and render_job_report is not None:
        if not bool(render_job_report.get("ready", False)):
            blockers = ", ".join(str(b) for b in render_job_report.get("blockers", ()))
            issues.append(
                QCIssue(
                    code="render_plan_blocked",
                    severity="warning",
                    message=f"Render tayyorlashda to'siqlar mavjud: {blockers or 'noma`lum'}",
                    repair_suggestion="Render sozlamalari va apparat talablarini tekshiring.",
                )
            )
        else:
            checks_passed.append("render_readiness")

    error_count = sum(1 for item in issues if item.severity == "error")
    warning_count = sum(1 for item in issues if item.severity == "warning")
    repaired_count = sum(1 for item in issues if item.repaired)

    status: Literal["passed", "passed_with_warnings", "blocked"]
    if error_count > 0:
        status = "blocked"
    elif warning_count > 0:
        status = "passed_with_warnings"
    else:
        status = "passed"

    report = QCReport(
        profile_id=profile.profile_id if profile is not None else None,
        status=status,
        delivery_allowed=error_count == 0,
        error_count=error_count,
        warning_count=warning_count,
        repaired_count=repaired_count,
        checks_passed=tuple(checks_passed),
        issues=tuple(issues),
    )
    return report.model_dump(mode="json", by_alias=True)


__all__ = ["QCIssue", "QCReport", "inspect_delivery_qc"]
