"""Phase 5 Motion & Graphics Engine: profile-aware keyframed title/shape templates.

Produces editable, frame-accurate motion graphics plans for all eight creative
profiles without altering original media. Generated graphics are explicitly
marked with deterministic template provenance.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from wedding_editor.core.creative_profiles import CreativeProfile


class MotionKeyframe(BaseModel):
    """Single keyframe normalized to safe-area coordinates."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    frame: int = Field(ge=0)
    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    scale: float = Field(default=1.0, gt=0.0, le=5.0)
    opacity: float = Field(default=1.0, ge=0.0, le=1.0)
    easing: Literal["linear", "ease_in_out", "spring"] = "ease_in_out"


class MotionLayer(BaseModel):
    """Editable motion graphic or typography layer on TITLE / OVERLAY tracks."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    layer_id: str = Field(min_length=1, max_length=64)
    kind: Literal["kinetic_title", "lower_third", "shape_accent", "cta_badge"]
    track_role: Literal["TITLE", "OVERLAY"]
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    text: str | None = Field(default=None, max_length=120)
    accent_color_hex: str = Field(default="#2563EB", pattern=r"^#[0-9A-Fa-f]{6}$")
    keyframes: tuple[MotionKeyframe, ...]
    provenance: Literal["deterministic_template"] = "deterministic_template"

    @model_validator(mode="after")
    def validate_keyframes(self) -> MotionLayer:
        if self.end_frame <= self.start_frame:
            raise ValueError("MotionLayer end_frame must exceed start_frame.")
        if not self.keyframes:
            raise ValueError("MotionLayer requires at least one keyframe.")
        frames = [kf.frame for kf in self.keyframes]
        if frames != sorted(frames):
            raise ValueError("MotionLayer keyframes must be ordered chronologically.")
        return self


def build_motion_plan(
    profile: CreativeProfile | None,
    *,
    sequence_name: str,
    duration_frames: int,
) -> dict[str, Any]:
    """Generate profile-appropriate editable motion graphics and safe-zone plan."""
    fps_num = profile.fps_num if profile else 25
    fps_den = profile.fps_den if profile else 1
    width = profile.width if profile else 1920
    height = profile.height if profile else 1080
    profile_id = profile.profile_id if profile else "default"
    project_type = profile.project_type if profile else "custom"
    total_frames = max(25, duration_frames)

    intro_end = min(total_frames, max(25, round(3.0 * fps_num / fps_den)))
    layers: list[MotionLayer] = []

    if project_type == "motion":
        layers.append(
            MotionLayer(
                layer_id="motion-kinetic-intro",
                kind="kinetic_title",
                track_role="TITLE",
                start_frame=0,
                end_frame=intro_end,
                text=sequence_name,
                accent_color_hex="#6366F1",
                keyframes=(
                    MotionKeyframe(
                        frame=0, x=0.5, y=0.62, scale=0.85, opacity=0.0, easing="spring"
                    ),
                    MotionKeyframe(
                        frame=max(1, intro_end // 3),
                        x=0.5,
                        y=0.5,
                        scale=1.0,
                        opacity=1.0,
                        easing="spring",
                    ),
                    MotionKeyframe(
                        frame=intro_end,
                        x=0.5,
                        y=0.45,
                        scale=1.04,
                        opacity=0.0,
                        easing="ease_in_out",
                    ),
                ),
            )
        )
        layers.append(
            MotionLayer(
                layer_id="motion-shape-accent",
                kind="shape_accent",
                track_role="OVERLAY",
                start_frame=0,
                end_frame=intro_end,
                accent_color_hex="#22D3EE",
                keyframes=(
                    MotionKeyframe(frame=0, x=0.15, y=0.82, scale=0.6, opacity=0.0),
                    MotionKeyframe(
                        frame=max(1, intro_end // 2), x=0.5, y=0.82, scale=1.0, opacity=0.9
                    ),
                    MotionKeyframe(frame=intro_end, x=0.85, y=0.82, scale=0.6, opacity=0.0),
                ),
            )
        )
    elif project_type in {"social", "commercial", "product"}:
        layers.append(
            MotionLayer(
                layer_id="hook-title-card",
                kind="kinetic_title",
                track_role="TITLE",
                start_frame=0,
                end_frame=intro_end,
                text=sequence_name,
                accent_color_hex="#2563EB",
                keyframes=(
                    MotionKeyframe(frame=0, x=0.5, y=0.22, scale=0.92, opacity=0.0),
                    MotionKeyframe(
                        frame=max(1, intro_end // 4), x=0.5, y=0.2, scale=1.0, opacity=1.0
                    ),
                    MotionKeyframe(frame=intro_end, x=0.5, y=0.2, scale=1.0, opacity=0.0),
                ),
            )
        )
        if total_frames >= 50:
            cta_start = max(0, total_frames - intro_end)
            layers.append(
                MotionLayer(
                    layer_id="cta-outro-badge",
                    kind="cta_badge",
                    track_role="OVERLAY",
                    start_frame=cta_start,
                    end_frame=total_frames,
                    text="CTA / Batafsil",
                    accent_color_hex="#10B981",
                    keyframes=(
                        MotionKeyframe(frame=cta_start, x=0.5, y=0.82, scale=0.9, opacity=0.0),
                        MotionKeyframe(
                            frame=min(total_frames, cta_start + 10),
                            x=0.5,
                            y=0.8,
                            scale=1.0,
                            opacity=1.0,
                        ),
                    ),
                )
            )
    else:
        layers.append(
            MotionLayer(
                layer_id="opening-lower-third",
                kind="lower_third",
                track_role="TITLE",
                start_frame=0,
                end_frame=intro_end,
                text=sequence_name,
                accent_color_hex="#D97706",
                keyframes=(
                    MotionKeyframe(frame=0, x=0.12, y=0.86, scale=1.0, opacity=0.0),
                    MotionKeyframe(
                        frame=max(1, intro_end // 4), x=0.12, y=0.85, scale=1.0, opacity=1.0
                    ),
                    MotionKeyframe(frame=intro_end, x=0.12, y=0.85, scale=1.0, opacity=0.0),
                ),
            )
        )

    return {
        "schema": "ai-editor-motion-plan/1",
        "profile_id": profile_id,
        "project_type": project_type,
        "sequence": {
            "width": width,
            "height": height,
            "fps_num": fps_num,
            "fps_den": fps_den,
        },
        "safe_area_ratio": 0.05,
        "layer_count": len(layers),
        "layers": [item.model_dump(mode="json") for item in layers],
        "source_policy": "generated_template_separate_from_sources",
    }


__all__ = [
    "MotionKeyframe",
    "MotionLayer",
    "build_motion_plan",
]
