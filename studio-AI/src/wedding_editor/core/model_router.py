"""Adaptive Control & AI Model Router with budget limits and confidence gates."""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExecutionTier = Literal["deterministic_local", "hybrid_ai", "cloud_reasoning"]


class AdaptivePolicy(BaseModel):
    """Constraints governing AI module selection, AI budget, and confirmation gates."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_credits_per_job: int = Field(default=25, ge=0, le=500)
    min_confidence_threshold: float = Field(default=0.65, ge=0.0, le=1.0)
    allow_cloud_ai: bool = False
    require_confirmation_for: tuple[str, ...] = (
        "overwrite_premiere_sequence",
        "execute_final_render",
        "paid_cloud_ai_routing",
    )


class RouteDecision(BaseModel):
    """Auditable routing and adaptive control decision for one job."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: ExecutionTier
    selected_model: str
    complexity_score: float = Field(ge=0.0, le=1.0)
    estimated_credits: int = Field(ge=0)
    confidence: float = Field(ge=0.0, le=1.0)
    warnings: tuple[str, ...] = ()
    confirmation_required_ops: tuple[str, ...] = ()
    auto_decision_allowed: bool = True


class ModelRouter:
    """Adaptive controller selecting local vs cloud AI modules under budget limits."""

    def __init__(self, policy: AdaptivePolicy | None = None) -> None:
        self.policy = policy or AdaptivePolicy()

    @staticmethod
    def has_cloud_credentials() -> bool:
        return bool(
            os.environ.get("STUDIO_AI_CLOUD_API_KEY") or os.environ.get("GEMINI_API_KEY")
        )

    def plan_route(
        self,
        *,
        clip_count: int,
        camera_count: int,
        has_transcript: bool,
        profile_id: str,
        confidence: float = 0.85,
        available_credits: int | None = None,
    ) -> RouteDecision:
        """Select execution tier, verify budget, and gate low-confidence decisions."""
        raw_complexity = (
            min(clip_count / 40.0, 0.45)
            + min(max(0, camera_count - 1) * 0.2, 0.3)
            + (0.15 if has_transcript else 0.0)
            + (0.10 if profile_id in {"wedding_cinematic", "commercial_brand"} else 0.05)
        )
        complexity = round(min(1.0, max(0.05, raw_complexity)), 3)
        warnings: list[str] = []
        confirm_ops: list[str] = ["execute_final_render"]

        cloud_ready = self.policy.allow_cloud_ai and self.has_cloud_credentials()
        if complexity >= 0.70 and cloud_ready:
            tier: ExecutionTier = "cloud_reasoning"
            selected_model = "studio-ai-cloud-director-v1"
            estimated_credits = 12
            confirm_ops.append("paid_cloud_ai_routing")
        elif complexity >= 0.35:
            tier = "hybrid_ai"
            selected_model = "studio-ai-hybrid-core-v1"
            estimated_credits = 4 if cloud_ready else 0
        else:
            tier = "deterministic_local"
            selected_model = "studio-ai-local-heuristic-v1"
            estimated_credits = 0

        if estimated_credits > self.policy.max_credits_per_job:
            warnings.append("ai_credit_budget_exceeded_fallback_local")
            tier = "deterministic_local"
            selected_model = "studio-ai-local-heuristic-v1"
            estimated_credits = 0

        if available_credits is not None and estimated_credits > available_credits:
            warnings.append("insufficient_ai_credits_fallback_local")
            tier = "deterministic_local"
            selected_model = "studio-ai-local-heuristic-v1"
            estimated_credits = 0

        auto_allowed = confidence >= self.policy.min_confidence_threshold
        if not auto_allowed:
            thresh = self.policy.min_confidence_threshold
            warnings.append(f"low_confidence_warning:{confidence:.2f}<{thresh:.2f}")
            confirm_ops.append("review_low_confidence_cuts")

        return RouteDecision(
            tier=tier,
            selected_model=selected_model,
            complexity_score=complexity,
            estimated_credits=estimated_credits,
            confidence=confidence,
            warnings=tuple(warnings),
            confirmation_required_ops=tuple(dict.fromkeys(confirm_ops)),
            auto_decision_allowed=auto_allowed,
        )


__all__ = ["AdaptivePolicy", "ExecutionTier", "ModelRouter", "RouteDecision"]
