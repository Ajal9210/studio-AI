"""Tests for HybridCreativeMemory, ModelRouter, and EditPreservationEngine."""

from __future__ import annotations

from pathlib import Path

from wedding_editor.analysis.edit_preservation import (
    PremiereClipSnapshot,
    PremiereTrackSnapshot,
    SequenceSnapshot,
    merge_with_preserved_edits,
)
from wedding_editor.core.creative_memory import (
    HybridCreativeMemory,
    load_creative_memory,
    save_creative_memory,
)
from wedding_editor.core.model_router import AdaptivePolicy, ModelRouter
from wedding_editor.core.models import EDL, EDLItem, SequenceSettings


def test_creative_memory_learns_and_persists(tmp_path: Path) -> None:
    mem_file = tmp_path / "memory.json"
    memory = HybridCreativeMemory()
    memory.record_feedback(
        profile_id="wedding_cinematic",
        suggestion_kind="tighter_pacing",
        accepted=True,
        pacing_delta_seconds=-0.5,
        preferred_transition="dissolve",
        preferred_color_look="warm_cinematic",
    )
    save_creative_memory(memory, mem_file)
    reloaded = load_creative_memory(mem_file)
    prof = reloaded.get_profile_memory("wedding_cinematic")
    assert prof.accepted_count == 1
    assert prof.pacing_bias_seconds < 0.0
    assert prof.preferred_transition == "dissolve"
    bmin, bmax = reloaded.effective_shot_bounds("wedding_cinematic", base_min=3.5, base_max=7.0)
    assert bmin < 3.5 and bmax < 7.0


def test_model_router_enforces_budget_and_confidence_gate() -> None:
    router = ModelRouter(AdaptivePolicy(max_credits_per_job=10, min_confidence_threshold=0.70))
    decision = router.plan_route(
        clip_count=50,
        camera_count=3,
        has_transcript=True,
        profile_id="wedding_cinematic",
        confidence=0.55,
    )
    assert decision.auto_decision_allowed is False
    assert any("low_confidence_warning" in w for w in decision.warnings)
    assert "review_low_confidence_cuts" in decision.confirmation_required_ops


def test_edit_preservation_keeps_manual_trims_and_excludes_deleted_clips() -> None:
    seq = SequenceSettings(fps_num=25, fps_den=1, width=1920, height=1080, audio_rate=48000)
    prev_edl = EDL(
        sequence=seq,
        total_frames=200,
        items=(
            EDLItem(
                id="old-1",
                item_type="video",
                media_id="m1",
                track=1,
                source_in_frame=0,
                source_out_frame=100,
                timeline_in_frame=0,
                timeline_out_frame=100,
            ),
            EDLItem(
                id="old-2",
                item_type="video",
                media_id="m2",
                track=1,
                source_in_frame=0,
                source_out_frame=100,
                timeline_in_frame=100,
                timeline_out_frame=200,
            ),
        ),
    )
    new_ai_edl = EDL(
        sequence=seq,
        total_frames=300,
        items=(
            *prev_edl.items,
            EDLItem(
                id="new-3",
                item_type="video",
                media_id="m3",
                track=1,
                source_in_frame=0,
                source_out_frame=100,
                timeline_in_frame=200,
                timeline_out_frame=300,
            ),
        ),
    )
    # User trimmed m1 to 1.0..3.0s and deleted m2
    snap = SequenceSnapshot(
        sequence_name="Wedding Edit",
        tracks=(
            PremiereTrackSnapshot(
                media_type="VIDEO",
                index=1,
                clips=(
                    PremiereClipSnapshot(
                        name="cam1.mp4",
                        media_path="C:/Media/cam1.mp4",
                        start_seconds=0.0,
                        end_seconds=2.0,
                        in_seconds=1.0,
                        out_seconds=3.0,
                    ),
                ),
            ),
        ),
    )
    merged, report = merge_with_preserved_edits(
        ai_edl=new_ai_edl,
        previous_ai_edl=prev_edl,
        user_snapshot=snap,
        media_paths={"m1": "cam1.mp4", "m2": "cam2.mp4", "m3": "cam3.mp4"},
    )
    assert report.preserved_clip_count == 1
    assert report.excluded_deleted_count == 1
    assert report.ai_appended_count == 1
    assert [it.media_id for it in merged.items] == ["m1", "m3"]
    assert merged.items[0].source_in_frame == 25
    assert merged.items[0].source_out_frame == 75
