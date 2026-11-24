from __future__ import annotations

from pathlib import Path

from wedding_editor.premiere_project_store import PremiereProjectStore
from wedding_editor.premiere_qc import SNAPSHOT_SCHEMA


def _snapshot(*, project_path: str, start: float = 0.0, clip_name: str = "clip") -> dict:
    clip = {
        "name": clip_name,
        "start_seconds": start,
        "end_seconds": start + 5.0,
        "in_seconds": 0.0,
        "out_seconds": 5.0,
        "media_name": "camera.mp4",
        "media_path": "C:/Project/Media/camera.mp4",
    }
    return {
        "schema": SNAPSHOT_SCHEMA,
        "status": "read",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "project": {"path": project_path},
        "sequence": {
            "name": "AI Edit",
            "sequence_id": "sequence-123",
            "fps_estimate": 25.0,
            "timebase_ticks": "10160640000",
            "frame_width": "1920",
            "frame_height": "1080",
        },
        "video_tracks": [{"index": 0, "clip_count": 1, "clips": [clip]}],
        "audio_tracks": [],
    }


def test_project_store_persists_versions_and_skips_identical_snapshots(tmp_path: Path) -> None:
    database = tmp_path / "history.sqlite3"
    store = PremiereProjectStore(database)
    first = store.record_snapshot(_snapshot(project_path="C:/Project/Edit.prproj"))
    duplicate = store.record_snapshot(_snapshot(project_path="C:/Project/Edit.prproj"))
    changed = store.record_snapshot(
        _snapshot(project_path="C:/Project/Edit.prproj", start=2.0)
    )

    assert first["stored"] is True
    assert first["version_number"] == 1
    assert duplicate["stored"] is False
    assert duplicate["unchanged"] is True
    assert changed["stored"] is True
    assert changed["version_number"] == 2
    assert changed["change_summary"]["kind"] == "sequence_changed"
    assert changed["change_summary"]["modified_clips"] == 1

    reopened = PremiereProjectStore(database)
    versions = reopened.list_versions(sequence_id="sequence-123")
    assert [item["version_number"] for item in versions] == [2, 1]
    assert versions[0]["change_summary"]["modified_clips"] == 1


def test_project_store_keeps_different_projects_separate(tmp_path: Path) -> None:
    store = PremiereProjectStore(tmp_path / "history.sqlite3")
    one = store.record_snapshot(_snapshot(project_path="C:/Project/One.prproj"))
    two = store.record_snapshot(_snapshot(project_path="C:/Project/Two.prproj"))

    assert one["version_number"] == 1
    assert two["version_number"] == 1
    assert len(store.list_versions()) == 2


def test_project_store_rejects_mutable_or_invalid_snapshot(tmp_path: Path) -> None:
    import pytest

    from wedding_editor.premiere_project_store import PremiereProjectStoreError

    snapshot = _snapshot(project_path="C:/Project/Edit.prproj")
    snapshot["project_modified"] = True
    store = PremiereProjectStore(tmp_path / "history.sqlite3")
    with pytest.raises(PremiereProjectStoreError):
        store.record_snapshot(snapshot)
