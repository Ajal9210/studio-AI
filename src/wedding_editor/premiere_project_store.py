"""Durable, local-only version history for Premiere sequence snapshots."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from wedding_editor.premiere_qc import validate_read_only_snapshot


class PremiereProjectStoreError(RuntimeError):
    """Raised when local Premiere project history cannot be safely stored."""


class PremiereProjectStore:
    """SQLite-backed local history. No media bytes or cloud calls are involved."""

    SCHEMA_VERSION = 1

    def __init__(self, database_path: Path) -> None:
        candidate = database_path.expanduser()
        if candidate.is_symlink():
            raise PremiereProjectStoreError("Project history database must not be a symbolic link.")
        try:
            self.database_path = candidate.resolve(strict=False)
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
        except (OSError, RuntimeError) as exc:
            raise PremiereProjectStoreError(
                "Could not prepare local Premiere project history storage."
            ) from exc
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        return connection

    def _initialize(self) -> None:
        try:
            with closing(self._connect()) as db, db:
                db.execute("PRAGMA journal_mode = WAL")
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                row = db.execute(
                    "SELECT value FROM schema_meta WHERE key = 'schema_version'"
                ).fetchone()
                if row is not None and row["value"] != str(self.SCHEMA_VERSION):
                    raise PremiereProjectStoreError("Unsupported Premiere project history schema.")
                db.execute(
                    "INSERT OR IGNORE INTO schema_meta(key, value) VALUES('schema_version', ?)",
                    (str(self.SCHEMA_VERSION),),
                )
                db.execute(
                    """
                    CREATE TABLE IF NOT EXISTS sequence_versions (
                        version_id TEXT PRIMARY KEY,
                        project_key TEXT NOT NULL,
                        sequence_key TEXT NOT NULL,
                        sequence_name TEXT NOT NULL,
                        sequence_id TEXT,
                        content_sha256 TEXT NOT NULL,
                        snapshot_json TEXT NOT NULL,
                        change_summary_json TEXT NOT NULL,
                        created_at TEXT NOT NULL,
                        version_number INTEGER NOT NULL,
                        UNIQUE(project_key, sequence_key, version_number)
                    )
                    """
                )
                db.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_sequence_versions_lookup
                    ON sequence_versions(project_key, sequence_key, version_number DESC)
                    """
                )
        except sqlite3.Error as exc:
            raise PremiereProjectStoreError(
                "Could not initialize local Premiere project history."
            ) from exc

    @staticmethod
    def _identity(snapshot: dict[str, Any]) -> tuple[str, str, str, str]:
        sequence = snapshot["sequence"]
        name = str(sequence.get("name") or "").strip()[:256]
        sequence_id = sequence.get("sequence_id")
        if not isinstance(sequence_id, str) or not sequence_id.strip():
            raise ValueError(
                "Premiere sequence ID is unavailable; history cannot be safely scoped."
            )
        sequence_id = sequence_id.strip()[:256]
        if not name:
            raise ValueError("Premiere sequence name is unavailable.")

        project = snapshot.get("project")
        project = project if isinstance(project, dict) else {}
        project_path = project.get("path")
        if not isinstance(project_path, str) or not project_path.strip():
            raise ValueError(
                "Save the Premiere project before creating timeline history; "
                "a stable project path is required."
            )
        normalized_path = project_path.strip().replace("\\\\", "/").rstrip("/").casefold()
        project_key = hashlib.sha256(normalized_path.encode("utf-8")).hexdigest()
        sequence_key = hashlib.sha256(sequence_id.encode("utf-8")).hexdigest()
        return project_key, sequence_key, name, sequence_id

    @staticmethod
    def _canonical(snapshot: dict[str, Any]) -> tuple[str, str]:
        # Ignore read-only status flags: version changes are based on actual
        # sequence metadata, tracks, clips, timing and media references.
        payload = {
            "sequence": snapshot["sequence"],
            "video_tracks": snapshot["video_tracks"],
            "audio_tracks": snapshot["audio_tracks"],
        }
        encoded = json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return encoded, hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    @staticmethod
    def _changes(previous: dict[str, Any] | None, current: dict[str, Any]) -> dict[str, Any]:
        if previous is None:
            return {
                "kind": "initial_snapshot",
                "added_clips": None,
                "removed_clips": None,
                "modified_clips": None,
                "track_layout_changed": None,
            }

        def clips(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
            result: dict[str, dict[str, Any]] = {}
            for kind in ("video_tracks", "audio_tracks"):
                for track in snapshot[kind]:
                    for index, clip in enumerate(track["clips"]):
                        identity = json.dumps(
                            [kind, track["index"], index, clip.get("media_path"), clip.get("name")],
                            ensure_ascii=False,
                        )
                        result[identity] = clip
            return result

        old_clips, new_clips = clips(previous), clips(current)
        old_keys, new_keys = set(old_clips), set(new_clips)
        modified = [
            key for key in sorted(old_keys & new_keys)
            if old_clips[key] != new_clips[key]
        ]
        old_layout = [
            (kind, track["index"], track["clip_count"])
            for kind in ("video_tracks", "audio_tracks")
            for track in previous[kind]
        ]
        new_layout = [
            (kind, track["index"], track["clip_count"])
            for kind in ("video_tracks", "audio_tracks")
            for track in current[kind]
        ]
        return {
            "kind": (
                "sequence_changed"
                if old_keys != new_keys or modified or old_layout != new_layout
                or previous["sequence"] != current["sequence"]
                else "unchanged"
            ),
            "added_clips": len(new_keys - old_keys),
            "removed_clips": len(old_keys - new_keys),
            "modified_clips": len(modified),
            "track_layout_changed": old_layout != new_layout,
        }

    def record_snapshot(self, raw_snapshot: Any) -> dict[str, Any]:
        try:
            snapshot = validate_read_only_snapshot(raw_snapshot)
            project_key, sequence_key, sequence_name, sequence_id = self._identity(snapshot)
            encoded, digest = self._canonical(snapshot)
            snapshot_json = json.dumps(
                snapshot, ensure_ascii=False, sort_keys=True, allow_nan=False
            )
            with closing(self._connect()) as db, db:
                previous_row = db.execute(
                    """
                    SELECT snapshot_json, content_sha256, version_number
                    FROM sequence_versions
                    WHERE project_key = ? AND sequence_key = ?
                    ORDER BY version_number DESC LIMIT 1
                    """,
                    (project_key, sequence_key),
                ).fetchone()
                if previous_row is not None and previous_row["content_sha256"] == digest:
                    return {
                        "stored": False,
                        "unchanged": True,
                        "version_number": int(previous_row["version_number"]),
                        "version_id": None,
                        "change_summary": {"kind": "unchanged"},
                    }
                previous = (
                    json.loads(previous_row["snapshot_json"])
                    if previous_row is not None else None
                )
                summary = self._changes(previous, snapshot)
                version_number = int(previous_row["version_number"]) + 1 if previous_row else 1
                version_id = uuid.uuid4().hex
                created_at = datetime.now(UTC).isoformat()
                db.execute(
                    """
                    INSERT INTO sequence_versions(
                        version_id, project_key, sequence_key, sequence_name, sequence_id,
                        content_sha256, snapshot_json, change_summary_json,
                        created_at, version_number
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        version_id, project_key, sequence_key, sequence_name, sequence_id,
                        digest,
                        snapshot_json,
                        json.dumps(summary, ensure_ascii=False, sort_keys=True),
                        created_at, version_number,
                    ),
                )
            return {
                "stored": True,
                "unchanged": False,
                "version_id": version_id,
                "version_number": version_number,
                "created_at": created_at,
                "change_summary": summary,
            }
        except (sqlite3.Error, OSError, TypeError, ValueError) as exc:
            if isinstance(exc, PremiereProjectStoreError):
                raise
            raise PremiereProjectStoreError(
                "Could not save Premiere sequence version locally."
            ) from exc

    def list_versions(
        self, *, snapshot: Any | None = None, sequence_id: str | None = None,
        limit: int = 50
    ) -> list[dict[str, Any]]:
        """List history, optionally scoped to the exact Premiere project and sequence."""
        if isinstance(limit, bool) or not 1 <= limit <= 500:
            raise ValueError("Version history limit must be between 1 and 500.")
        project_key = sequence_key = None
        if snapshot is not None:
            validated = validate_read_only_snapshot(snapshot)
            project_key, sequence_key, _name, _sequence_id = self._identity(validated)
        try:
            with closing(self._connect()) as db:
                if project_key is not None and sequence_key is not None:
                    rows = db.execute(
                        """
                        SELECT version_id, sequence_name, sequence_id, version_number,
                               content_sha256, change_summary_json, created_at
                        FROM sequence_versions
                        WHERE project_key = ? AND sequence_key = ?
                        ORDER BY version_number DESC LIMIT ?
                        """,
                        (project_key, sequence_key, limit),
                    ).fetchall()
                elif sequence_id:
                    rows = db.execute(
                        """
                        SELECT version_id, sequence_name, sequence_id, version_number,
                               content_sha256, change_summary_json, created_at
                        FROM sequence_versions WHERE sequence_id = ?
                        ORDER BY created_at DESC LIMIT ?
                        """,
                        (sequence_id, limit),
                    ).fetchall()
                else:
                    rows = db.execute(
                        """
                        SELECT version_id, sequence_name, sequence_id, version_number,
                               content_sha256, change_summary_json, created_at
                        FROM sequence_versions ORDER BY created_at DESC LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
            return [
                {**dict(row), "change_summary": json.loads(row["change_summary_json"])}
                for row in rows
            ]
        except sqlite3.Error as exc:
            raise PremiereProjectStoreError(
                "Could not read local Premiere version history."
            ) from exc

    def get_version(self, version_id: str) -> dict[str, Any]:
        """Return one validated local snapshot for a future safe restore workflow."""
        if not isinstance(version_id, str) or not version_id or len(version_id) > 64:
            raise ValueError("Invalid Premiere version identifier.")
        try:
            with closing(self._connect()) as db:
                row = db.execute(
                    """
                    SELECT version_id, sequence_name, sequence_id, version_number,
                           content_sha256, snapshot_json, change_summary_json, created_at
                    FROM sequence_versions WHERE version_id = ?
                    """,
                    (version_id,),
                ).fetchone()
            if row is None:
                raise PremiereProjectStoreError("Premiere version was not found.")
            snapshot = validate_read_only_snapshot(json.loads(row["snapshot_json"]))
            _encoded, digest = self._canonical(snapshot)
            if digest != row["content_sha256"]:
                raise PremiereProjectStoreError("Premiere version integrity check failed.")
            return {
                "version_id": row["version_id"],
                "sequence_name": row["sequence_name"],
                "sequence_id": row["sequence_id"],
                "version_number": int(row["version_number"]),
                "created_at": row["created_at"],
                "change_summary": json.loads(row["change_summary_json"]),
                "snapshot": snapshot,
            }
        except (sqlite3.Error, json.JSONDecodeError, TypeError, ValueError) as exc:
            if isinstance(exc, PremiereProjectStoreError):
                raise
            raise PremiereProjectStoreError(
                "Could not read the requested Premiere version safely."
            ) from exc
