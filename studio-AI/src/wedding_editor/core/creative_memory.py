"""Hybrid Creative Memory for Studio AI (global, personal, per-profile & feedback)."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


def default_memory_dir() -> Path:
    """Return per-user local directory for creative memory outside SOURCE/OUTPUT."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KarimovProduction" / "AIEditor" / "memory"
    return Path.home() / "AppData" / "Local" / "KarimovProduction" / "AIEditor" / "memory"


class FeedbackEntry(BaseModel):
    """Single user accept/reject feedback record for an AI edit suggestion."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timestamp: str
    profile_id: str = Field(min_length=2, max_length=48)
    project_id: str = Field(default="default", min_length=1, max_length=80)
    suggestion_kind: str = Field(min_length=2, max_length=64)
    accepted: bool
    pacing_delta_seconds: float = Field(default=0.0, ge=-10.0, le=10.0)
    preferred_transition: str | None = Field(default=None, max_length=32)
    preferred_color_look: str | None = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=240)


class ProfileMemory(BaseModel):
    """Per-profile learned preferences accumulated from user approvals/rejections."""

    model_config = ConfigDict(extra="forbid")

    profile_id: str = Field(min_length=2, max_length=48)
    accepted_count: int = Field(default=0, ge=0)
    rejected_count: int = Field(default=0, ge=0)
    pacing_bias_seconds: float = Field(default=0.0, ge=-5.0, le=5.0)
    preferred_transition: str | None = None
    preferred_color_look: str | None = None
    music_gain_bias_db: float = Field(default=0.0, ge=-12.0, le=6.0)
    learned_decisions: list[str] = Field(default_factory=list)


class HybridCreativeMemory(BaseModel):
    """Combines global rules, personal taste, per-profile memory, and feedback."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["studio-ai-memory/1"] = Field(
        default="studio-ai-memory/1", alias="schema"
    )
    global_rules: tuple[str, ...] = (
        "protect_original_media_read_only",
        "preserve_speech_intelligibility",
        "avoid_jump_cuts_below_min_shot",
        "maintain_audio_loudness_ceiling",
    )
    personal_taste: dict[str, Any] = Field(
        default_factory=lambda: {
            "pacing_style": "balanced",
            "music_vs_speech": "speech_priority",
            "keep_manual_trims": True,
        }
    )
    profile_memories: dict[str, ProfileMemory] = Field(default_factory=dict)
    feedback_history: list[FeedbackEntry] = Field(default_factory=list)
    updated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())

    def get_profile_memory(self, profile_id: str) -> ProfileMemory:
        """Return existing per-profile memory or initialize defaults."""
        if profile_id not in self.profile_memories:
            self.profile_memories[profile_id] = ProfileMemory(profile_id=profile_id)
        return self.profile_memories[profile_id]

    def record_feedback(
        self,
        *,
        profile_id: str,
        suggestion_kind: str,
        accepted: bool,
        project_id: str = "default",
        pacing_delta_seconds: float = 0.0,
        preferred_transition: str | None = None,
        preferred_color_look: str | None = None,
        note: str = "",
    ) -> ProfileMemory:
        """Record an accepted or rejected AI suggestion and update profile taste."""
        entry = FeedbackEntry(
            timestamp=datetime.now(UTC).isoformat(),
            profile_id=profile_id,
            project_id=project_id,
            suggestion_kind=suggestion_kind,
            accepted=accepted,
            pacing_delta_seconds=pacing_delta_seconds,
            preferred_transition=preferred_transition,
            preferred_color_look=preferred_color_look,
            note=note[:240],
        )
        self.feedback_history.append(entry)
        if len(self.feedback_history) > 500:
            self.feedback_history = self.feedback_history[-500:]

        prof = self.get_profile_memory(profile_id)
        if accepted:
            prof.accepted_count += 1
            if pacing_delta_seconds != 0.0:
                updated_bias = prof.pacing_bias_seconds * 0.7 + pacing_delta_seconds * 0.3
                prof.pacing_bias_seconds = max(-5.0, min(5.0, round(updated_bias, 3)))
            if preferred_transition:
                prof.preferred_transition = preferred_transition
            if preferred_color_look:
                prof.preferred_color_look = preferred_color_look
            decision = f"accepted:{suggestion_kind}"
        else:
            prof.rejected_count += 1
            decision = f"rejected:{suggestion_kind}"
        if decision not in prof.learned_decisions:
            prof.learned_decisions.append(decision)
        self.updated_at = datetime.now(UTC).isoformat()
        return prof

    def effective_shot_bounds(
        self,
        profile_id: str,
        *,
        base_min: float,
        base_max: float,
    ) -> tuple[float, float]:
        """Apply learned pacing bias safely while preserving valid bounds."""
        prof = self.profile_memories.get(profile_id)
        if prof is None or prof.pacing_bias_seconds == 0.0:
            return base_min, base_max
        new_min = max(0.4, round(base_min + prof.pacing_bias_seconds, 2))
        new_max = max(new_min + 0.5, round(base_max + prof.pacing_bias_seconds, 2))
        return new_min, new_max


def load_creative_memory(memory_path: Path | None = None) -> HybridCreativeMemory:
    """Load persisted HybridCreativeMemory or return clean defaults."""
    path = memory_path or (default_memory_dir() / "creative_memory.json")
    if not path.is_file():
        return HybridCreativeMemory()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return HybridCreativeMemory.model_validate(raw)
    except (OSError, ValueError):
        return HybridCreativeMemory()


def save_creative_memory(
    memory: HybridCreativeMemory,
    memory_path: Path | None = None,
) -> Path:
    """Persist HybridCreativeMemory outside SOURCE roots."""
    path = (memory_path or (default_memory_dir() / "creative_memory.json")).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = memory.model_dump(mode="json", by_alias=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


__all__ = [
    "FeedbackEntry",
    "HybridCreativeMemory",
    "ProfileMemory",
    "default_memory_dir",
    "load_creative_memory",
    "save_creative_memory",
]
