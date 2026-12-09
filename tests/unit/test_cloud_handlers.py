from __future__ import annotations

import pytest

from wedding_editor.analysis.wedding_events import (
    WeddingEventLabel,
    WeddingEventObservation,
    WeddingEventsDocument,
    WeddingEvidence,
)
from wedding_editor.cloud.handlers import (
    build_cloud_task_handlers,
    build_default_cloud_worker,
)
from wedding_editor.cloud.worker import (
    CancellationToken,
    CloudTaskEnvelope,
    WorkerProtocolError,
)


def _document(
    *,
    state: str = "observed",
    confidence: float = 0.96,
    label: WeddingEventLabel = WeddingEventLabel.PARENTS_INTERVIEW,
    note_code: str = "event_context",
) -> WeddingEventsDocument:
    event = WeddingEventObservation(
        event_id="event-001",
        media_id="media-001",
        label=label,
        state=state,
        start_frame=100,
        end_frame=200,
        confidence=confidence,
        evidence=(
            WeddingEvidence(shot_id="shot-001", modality="visual", note_code=note_code),
        ),
        review_required=state != "observed",
    )
    return WeddingEventsDocument(
        media_id="media-001",
        fps_num=25,
        fps_den=1,
        duration_frames=1000,
        observations=(event,),
    )


def _run(
    document: WeddingEventsDocument | None = None,
    *,
    profile: str = "wedding_cinematic",
    prompt: str = "",
    options: dict | None = None,
) -> dict:
    handler = build_cloud_task_handlers()["creative_plan"]
    payload = options if options is not None else {
        "event_documents": [
            _document().model_dump(mode="json")
            if document is None
            else document.model_dump(mode="json")
        ],
        "shot_index": {"shot-001": ["media-001", 50, 250]},
    }
    envelope = CloudTaskEnvelope("task-001", "creative_plan", profile, prompt, payload)

    class RunningTaskConnector:
        def get_task(self, task_id: str) -> dict[str, str]:
            return {"id": task_id, "status": "running"}

    return handler(envelope, CancellationToken(RunningTaskConnector(), "task-001"))


def test_builds_canonical_20_stage_plan_from_validated_evidence() -> None:
    plan = _run()
    assert plan["scenario_id"] == "wedding_20_scene_montage"
    assert len(plan["scene_order"]) == 20
    assert plan["assignments"][0]["scene_id"] == "parents_interviews"
    assert plan["assignments"][0]["assignment"] == "automatic_candidate"
    assert plan["review_queue"] == []
    assert plan["automatic_render_allowed"] is False
    assert plan["source_policy"] == "read_only"
    assert plan["original_media_modified"] is False


def test_low_confidence_evidence_is_sent_to_manual_review() -> None:
    plan = _run(_document(state="uncertain", confidence=0.42))
    assert plan["assignments"][0]["assignment"] == "manual_review"
    assert plan["assignments"][0]["review_required"] is True
    assert plan["review_queue"][0]["review_required"] is True


def test_unmapped_semantic_label_is_not_assigned_to_a_scene() -> None:
    plan = _run(_document(label=WeddingEventLabel.CEREMONY, note_code="ceremony_visual"))
    assert plan["assignments"] == []
    assert plan["review_queue"][0]["reason"] == "no_scene_mapping"


@pytest.mark.parametrize(
    "profile,prompt,document",
    [
        ("event_documentary", "", None),
        ("wedding_cinematic", "private free text", None),
        ("wedding_cinematic", "", _document(note_code="john_smith")),
    ],
)
def test_unsupported_or_personal_task_metadata_fails_closed(
    profile: str,
    prompt: str,
    document: WeddingEventsDocument | None,
) -> None:
    with pytest.raises(WorkerProtocolError):
        _run(document, profile=profile, prompt=prompt)


def test_invalid_shot_frame_range_fails_closed() -> None:
    with pytest.raises(WorkerProtocolError):
        _run(
            options={
                "event_documents": [_document().model_dump(mode="json")],
                "shot_index": {"shot-001": ["media-001", 300, 250]},
            }
        )


def test_unexpected_task_option_is_rejected() -> None:
    with pytest.raises(WorkerProtocolError):
        _run(
            options={
                "event_documents": [_document().model_dump(mode="json")],
                "shot_index": {"shot-001": ["media-001", 50, 250]},
                "filename": "private.mp4",
            }
        )


def test_default_worker_claims_only_the_tested_wedding_handler_profile() -> None:
    class IdleConnector:
        def __init__(self) -> None:
            self.claim: tuple[str, list[str] | None, list[str] | None] | None = None

        def claim_task(self, device_id, supported_task_types=None, supported_profiles=None):
            self.claim = (device_id, supported_task_types, supported_profiles)
            return {"task": None}

    connector = IdleConnector()
    worker = build_default_cloud_worker(connector, "desktop-worker-0001")

    assert worker.enabled is True
    assert worker.run_once().status == "idle"
    assert connector.claim == (
        "desktop-worker-0001",
        ["creative_plan"],
        ["wedding_cinematic"],
    )
