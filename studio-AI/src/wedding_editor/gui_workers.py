"""GUI fon vazifalari: natijalarni thread-safe navbat orqali qaytaradi.

Worker funksiyalari Tkinter'ga tegmaydi. Ular faqat ishni bajaradi va
``(muvaffaqiyat, natija|istisno)`` juftligini navbatga qo'yadi; GUI oqimi
(keyingi ``after`` poll) navbatdan o'qib, oynani yangilaydi. Shu tufayli
xatolar yo'qolmaydi va oynasiz test qilish mumkin.
"""

from __future__ import annotations

import queue
from collections.abc import Callable
from pathlib import Path

from .analysis.text_engine import SupportedLanguage
from .core.config import AppConfig
from .core.policy import ProtectionPolicy
from .render.executor import RenderExecutionResult, execute_render_job
from .render.plan import RenderJob
from .render.progress import RenderProgress

__all__ = [
    "AutoPipeline",
    "AutoResult",
    "RenderJobEvent",
    "RenderResult",
    "Renderer",
    "run_auto_worker",
    "run_render_job_worker",
    "run_render_worker",
]

RenderResult = tuple[bool, Path | Exception]
RenderJobEvent = tuple[str, RenderProgress | RenderExecutionResult | Exception]
AutoResult = tuple[bool, dict[str, object] | Exception]

Renderer = Callable[[Path, str, AppConfig, ProtectionPolicy], Path]
AutoPipeline = Callable[..., dict[str, object]]


def run_render_worker(
    index_path: Path,
    media_id: str,
    config: AppConfig,
    policy: ProtectionPolicy,
    results: queue.Queue[RenderResult],
    *,
    renderer: Renderer,
) -> None:
    """Bitta klip preview'ini yaratadi va natija/xatoni navbatga qo'yadi."""
    try:
        output = renderer(index_path, media_id, config, policy)
    except Exception as exc:  # GUI oqimi xatoni ko'rsatishi uchun ushlanadi
        results.put((False, exc))
    else:
        results.put((True, output))


def run_auto_worker(
    index_path: Path,
    config: AppConfig,
    policy: ProtectionPolicy,
    profile_id: str,
    results: queue.Queue[AutoResult],
    *,
    pipeline: AutoPipeline,
    subtitle_language: SupportedLanguage = "uz",
    transcript_path: Path | None = None,
    creative_memory: object | None = None,
    user_sequence_snapshot: object | None = None,
) -> None:
    """AI montaj pipeline'ini ishga tushiradi va natija/xatoni navbatga qo'yadi."""
    try:
        kwargs: dict[str, object] = {
            "config": config,
            "policy": policy,
            "profile_id": profile_id,
        }
        if subtitle_language != "uz":
            kwargs["subtitle_language"] = subtitle_language
        if transcript_path is not None:
            kwargs["transcript_path"] = transcript_path
        if creative_memory is not None:
            kwargs["creative_memory"] = creative_memory
        if user_sequence_snapshot is not None:
            kwargs["user_sequence_snapshot"] = user_sequence_snapshot
        report = pipeline(index_path, **kwargs)
    except Exception as exc:  # GUI oqimi xatoni ko'rsatishi uchun ushlanadi
        results.put((False, exc))
    else:
        results.put((True, report))


def run_render_job_worker(
    job: RenderJob,
    policy: ProtectionPolicy,
    events: queue.Queue[RenderJobEvent],
    *,
    renderer: Callable[..., RenderExecutionResult] = execute_render_job,
) -> None:
    """Execute a confirmed RenderJob off the Tk thread and queue progress/events."""

    def report_progress(update: RenderProgress) -> None:
        events.put(("progress", update))

    try:
        result = renderer(job, policy, progress_callback=report_progress)
    except Exception as exc:  # GUI oqimi xatoni ko'rsatishi uchun ushlanadi
        events.put(("failed", exc))
    else:
        events.put(("completed", result))
