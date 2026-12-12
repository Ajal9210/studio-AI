"""Persistent Render Manager: preflight, queue state, cancellation and recovery."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.render.executor import (
    RenderExecutionResult,
    execute_render_job,
    preflight_render_capabilities,
)
from wedding_editor.render.plan import RenderJob
from wedding_editor.render.progress import RenderCancellationToken, RenderCancelledError

QueueState = Literal["queued", "running", "completed", "cancelled", "failed"]


class RenderQueueEntry(BaseModel):
    """Persistent state record for one queued or executed RenderJob."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: str = Field(min_length=1)
    job_path: str = Field(min_length=1)
    output_path: str = Field(min_length=1)
    profile_id: str
    preset_id: str
    state: QueueState = "queued"
    progress_percent: float = Field(default=0.0, ge=0.0, le=100.0)
    receipt_path: str | None = None
    warnings: tuple[str, ...] = ()
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RenderQueueDocument(BaseModel):
    """Atomic JSON snapshot of all render queue entries."""

    schema_version: Literal[1] = 1
    model_config = ConfigDict(frozen=True, extra="forbid")

    entries: tuple[RenderQueueEntry, ...] = ()


class RenderManager:
    """Thread-safe local render queue with preflight, cancellation and recovery."""

    def __init__(
        self,
        queue_dir: Path,
        *,
        config: AppConfig,
        policy: ProtectionPolicy,
    ) -> None:
        resolved = queue_dir.resolve()
        if policy.role_of(resolved) is not PathRole.OUTPUT:
            raise PermissionError("Render queue papkasi tasdiqlangan OUTPUT ichida emas.")
        self.queue_dir = resolved
        self.jobs_dir = self.queue_dir / "jobs"
        self.state_path = self.queue_dir / "render_queue.json"
        self.config = config
        self.policy = policy
        self._lock = threading.Lock()
        self._tokens: dict[str, RenderCancellationToken] = {}
        self.queue_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)

    def _load(self) -> list[RenderQueueEntry]:
        if not self.state_path.is_file():
            return []
        doc = RenderQueueDocument.model_validate_json(
            self.state_path.read_text(encoding="utf-8")
        )
        return list(doc.entries)

    def _save(self, entries: list[RenderQueueEntry]) -> None:
        doc = RenderQueueDocument(entries=tuple(entries))
        tmp = self.state_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(doc.model_dump(mode="json"), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(self.state_path)

    def list_entries(self) -> tuple[RenderQueueEntry, ...]:
        with self._lock:
            return tuple(self._load())

    def get_entry(self, job_id: str) -> RenderQueueEntry:
        with self._lock:
            for item in self._load():
                if item.job_id == job_id:
                    return item
        raise KeyError(f"Render job navbatda topilmadi: {job_id}")

    def submit(self, job: RenderJob) -> RenderQueueEntry:
        """Preflight hardware/codec capabilities and enqueue the RenderJob."""
        rec = preflight_render_capabilities(job)
        with self._lock:
            entries = self._load()
            for existing in entries:
                if existing.job_id == job.job_id and existing.state in {"queued", "running"}:
                    raise ValueError(f"Job allaqachon navbatda: {job.job_id}")
            job_file = self.jobs_dir / f"{job.job_id}.json"
            job_file.write_text(
                json.dumps(job.model_dump(mode="json"), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            now = datetime.now(UTC)
            entry = RenderQueueEntry(
                job_id=job.job_id,
                job_path=str(job_file),
                output_path=job.output_path,
                profile_id=job.plan.profile_id,
                preset_id=job.plan.preset_id,
                state="queued",
                progress_percent=0.0,
                warnings=rec.warnings,
                created_at=now,
                updated_at=now,
            )
            entries = [e for e in entries if e.job_id != job.job_id]
            entries.append(entry)
            self._save(entries)
            return entry

    def _update_entry(self, job_id: str, **updates: object) -> RenderQueueEntry:
        with self._lock:
            entries = self._load()
            updated_list: list[RenderQueueEntry] = []
            target: RenderQueueEntry | None = None
            for item in entries:
                if item.job_id == job_id:
                    target = item.model_copy(
                        update={**updates, "updated_at": datetime.now(UTC)}
                    )
                    updated_list.append(target)
                else:
                    updated_list.append(item)
            if target is None:
                raise KeyError(f"Render job topilmadi: {job_id}")
            self._save(updated_list)
            return target

    def cancel(self, job_id: str) -> RenderQueueEntry:
        """Cancel a queued job or signal a running job's cancellation token."""
        with self._lock:
            token = self._tokens.get(job_id)
        if token is not None:
            token.cancel()
        entry = self.get_entry(job_id)
        if entry.state in {"queued", "running"}:
            return self._update_entry(
                job_id,
                state="cancelled",
                error="Foydalanuvchi tomonidan bekor qilindi.",
            )
        return entry

    def recover_interrupted(self) -> int:
        """Reset interrupted running jobs back to queued without removing completed ones."""
        recovered = 0
        with self._lock:
            entries = self._load()
            new_entries: list[RenderQueueEntry] = []
            for item in entries:
                if item.state == "running":
                    new_entries.append(
                        item.model_copy(
                            update={
                                "state": "queued",
                                "progress_percent": 0.0,
                                "error": "Oldingi jarayon uzilgan, qayta navbatga qo'yildi.",
                                "updated_at": datetime.now(UTC),
                            }
                        )
                    )
                    recovered += 1
                else:
                    new_entries.append(item)
            if recovered:
                self._save(new_entries)
        return recovered

    def run_job(self, job_id: str) -> RenderQueueEntry:
        """Execute one queued render job safely with progress and receipt tracking."""
        entry = self.get_entry(job_id)
        if entry.state == "completed":
            return entry
        if entry.state != "queued":
            raise ValueError(f"Faqat queued holatdagi ish render qilinadi: {entry.state}")
        job = RenderJob.model_validate_json(Path(entry.job_path).read_text(encoding="utf-8"))
        token = RenderCancellationToken()
        with self._lock:
            self._tokens[job_id] = token
        self._update_entry(job_id, state="running", progress_percent=0.0, error=None)

        def on_progress(progress: object) -> None:
            pct = getattr(progress, "percent", 0.0)
            if isinstance(pct, (int, float)):
                self._update_entry(job_id, progress_percent=round(float(pct), 2))

        try:
            result: RenderExecutionResult = execute_render_job(
                job,
                config=self.config,
                policy=self.policy,
                cancellation=token,
                progress_callback=on_progress,
            )
        except RenderCancelledError:
            return self._update_entry(
                job_id,
                state="cancelled",
                error="Render bekor qilindi.",
            )
        except Exception as exc:
            return self._update_entry(
                job_id,
                state="failed",
                error=str(exc),
            )
        finally:
            with self._lock:
                self._tokens.pop(job_id, None)

        return self._update_entry(
            job_id,
            state="completed",
            progress_percent=100.0,
            receipt_path=str(result.receipt_path),
            error=None,
        )

    def run_next(self) -> RenderQueueEntry | None:
        """Run the oldest queued job in FIFO order, if any."""
        for item in self.list_entries():
            if item.state == "queued":
                return self.run_job(item.job_id)
        return None


__all__ = ["QueueState", "RenderManager", "RenderQueueDocument", "RenderQueueEntry"]
