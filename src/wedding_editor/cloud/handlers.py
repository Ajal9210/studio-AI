"""Metadata-only Cloud task handlers for evidence-backed Wedding review plans.

This module never opens local media, calls an AI provider, writes a Premiere
project, or starts a render. It only converts validated evidence metadata into
the canonical 20-stage review plan.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from pydantic import ValidationError

from wedding_editor.analysis.wedding_events import WeddingEventsDocument
from wedding_editor.analysis.wedding_story_plan import build_wedding_story_plan
from wedding_editor.core.errors import ConfigError, MediaError
from wedding_editor.wedding_scenario import load_wedding_scenario

from .worker import (
    CancellationToken,
    CloudTaskEnvelope,
    DesktopCloudWorker,
    TaskHandler,
    WorkerConnector,
    WorkerProtocolError,
)

SUPPORTED_CLOUD_PROFILES = ("wedding_cinematic",)
ALLOWED_EVIDENCE_NOTE_CODES = frozenset({"ceremony_visual", "event_context", "speech"})
_IDENTIFIER = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def _safe_identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise WorkerProtocolError(f"{field} must be an opaque identifier.")
    return value


def _parse_shot_index(value: Any) -> dict[str, tuple[str, int, int]]:
    if not isinstance(value, Mapping) or not 1 <= len(value) <= 1000:
        raise WorkerProtocolError("Wedding shot index is missing or too large.")

    parsed: dict[str, tuple[str, int, int]] = {}
    for raw_shot_id, raw_record in value.items():
        shot_id = _safe_identifier(raw_shot_id, "shot_id")
        if not isinstance(raw_record, (list, tuple)) or len(raw_record) != 3:
            raise WorkerProtocolError("Wedding shot index record is invalid.")
        media_id = _safe_identifier(raw_record[0], "media_id")
        start_frame, end_frame = raw_record[1], raw_record[2]
        if (
            isinstance(start_frame, bool)
            or not isinstance(start_frame, int)
            or isinstance(end_frame, bool)
            or not isinstance(end_frame, int)
            or start_frame < 0
            or end_frame <= start_frame
        ):
            raise WorkerProtocolError("Wedding shot frame range is invalid.")
        parsed[shot_id] = (media_id, start_frame, end_frame)
    return parsed


def _wedding_creative_plan(
    envelope: CloudTaskEnvelope,
    cancellation: CancellationToken,
) -> Mapping[str, Any]:
    """Build a review-only plan from Cloud-supplied evidence metadata."""
    if envelope.task_type != "creative_plan":
        raise WorkerProtocolError("Unsupported Cloud task type.")
    if envelope.profile not in SUPPORTED_CLOUD_PROFILES:
        raise WorkerProtocolError("Unsupported Wedding creative profile.")
    if envelope.prompt.strip():
        raise WorkerProtocolError("Creative-plan tasks must use structured evidence only.")

    options = envelope.options
    if set(options) != {"event_documents", "shot_index"}:
        raise WorkerProtocolError("Creative-plan task options do not match the metadata contract.")

    raw_documents = options.get("event_documents")
    if not isinstance(raw_documents, list) or not 1 <= len(raw_documents) <= 100:
        raise WorkerProtocolError("Wedding event documents are missing or too large.")

    shot_index = _parse_shot_index(options.get("shot_index"))
    documents: list[WeddingEventsDocument] = []
    observation_count = 0
    try:
        for raw_document in raw_documents:
            document = WeddingEventsDocument.model_validate(raw_document)
            _safe_identifier(document.media_id, "media_id")
            for event in document.observations:
                _safe_identifier(event.event_id, "event_id")
                _safe_identifier(event.media_id, "media_id")
                for evidence in event.evidence:
                    _safe_identifier(evidence.shot_id, "shot_id")
                    if evidence.note_code not in ALLOWED_EVIDENCE_NOTE_CODES:
                        raise WorkerProtocolError(
                            "Wedding evidence note codes must be approved non-personal identifiers."
                        )
            observation_count += len(document.observations)
            documents.append(document)
    except ValidationError as exc:
        raise WorkerProtocolError("Wedding event evidence failed schema validation.") from exc

    if not 1 <= observation_count <= 1000:
        raise WorkerProtocolError("Wedding event observation count is outside the supported range.")

    cancellation.raise_if_cancelled(force=True)
    try:
        plan = build_wedding_story_plan(
            load_wedding_scenario(),
            documents,
            shot_index=shot_index,
        )
    except (ConfigError, MediaError, ValueError) as exc:
        raise WorkerProtocolError(
            "Wedding evidence could not be mapped to the canonical scenario."
        ) from exc
    cancellation.raise_if_cancelled(force=True)
    return plan


def build_cloud_task_handlers() -> dict[str, TaskHandler]:
    """Return only task handlers with a deterministic, tested metadata contract."""
    return {"creative_plan": _wedding_creative_plan}


def build_default_cloud_worker(
    connector: WorkerConnector,
    device_id: str,
    *,
    authorization_check: Any | None = None,
) -> DesktopCloudWorker:
    """Create the production worker with its tested handler/profile allowlist."""
    return DesktopCloudWorker(
        connector,
        device_id,
        handlers=build_cloud_task_handlers(),
        supported_profiles=list(SUPPORTED_CLOUD_PROFILES),
        authorization_check=authorization_check,
    )
