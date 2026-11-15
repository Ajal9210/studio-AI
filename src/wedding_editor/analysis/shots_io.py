"""Versioned, no-clobber JSON storage for detected shots."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import Shot
from wedding_editor.core.safe_io import SafeWriter

SHOTS_SCHEMA = "wedding-shots/1"


class ShotsDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)
    schema_version: str = Field(default=SHOTS_SCHEMA, alias="schema")
    media_id: str
    relative_path: str
    source_sha256: str | None = None
    fps_num: int = Field(gt=0)
    fps_den: int = Field(gt=0)
    duration_frames: int = Field(gt=0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    detector: dict[str, Any]
    library: dict[str, str]
    shots: tuple[Shot, ...]

    def validate_invariants(self) -> None:
        if self.schema_version != SHOTS_SCHEMA:
            raise MediaError(f"Unsupported shots schema: {self.schema_version}")
        if not self.shots or self.shots[0].start_frame != 0:
            raise MediaError("Shots must be non-empty and the first shot must start at frame 0.")
        previous_end = 0
        for shot in self.shots:
            if shot.media_id != self.media_id or shot.start_frame != previous_end:
                raise MediaError("Shots must match media_id and be contiguous/non-overlapping.")
            previous_end = shot.end_frame
        if previous_end != self.duration_frames:
            raise MediaError("Last shot must end at duration_frames.")


def shard_relative_path(media_id: str) -> str:
    if not media_id or any(char in media_id for char in "/\\:"):
        raise MediaError("Unsafe media_id for shard path.")
    return f"shots/{media_id}.json"


def write_shard(writer: SafeWriter, document: ShotsDocument) -> Path:
    document.validate_invariants()
    return writer.write_json(
        shard_relative_path(document.media_id), document.model_dump(mode="json", by_alias=True)
    )


def read_shard(writer: SafeWriter, media_id: str) -> ShotsDocument:
    path = writer.path(shard_relative_path(media_id))
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        document = ShotsDocument.model_validate(payload)
        document.validate_invariants()
        if document.media_id != media_id:
            raise MediaError("Shard media_id does not match requested id.")
        return document
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise MediaError(f"Unable to read valid shots shard: {path}", hint=str(exc)) from exc


def merge_shards(writer: SafeWriter, media_ids: tuple[str, ...]) -> Path:
    documents = [read_shard(writer, media_id) for media_id in sorted(media_ids)]
    payload = {
        "schema": SHOTS_SCHEMA,
        "media_count": len(documents),
        "media": [item.model_dump(mode="json", by_alias=True) for item in documents],
    }
    return writer.write_json("shots.json", payload)
