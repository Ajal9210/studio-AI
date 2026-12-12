from __future__ import annotations

from copy import deepcopy

import pytest

from wedding_editor.analysis.sync_map import (
    SYNC_MAP_SCHEMA,
    build_verified_sync_map,
    validate_verified_sync_map,
)
from wedding_editor.core.errors import MediaError


def _payload() -> dict[str, object]:
    return {
        "schema": SYNC_MAP_SCHEMA,
        "status": "verified",
        "sequence_timebase": {"fps_num": 25, "fps_den": 1},
        "reference_camera": "CAM_A",
        "source_policy": "read_only",
        "automatic_timeline_alignment": False,
        "cameras": [
            {
                "camera_id": "CAM_A",
                "source": {"relative_path": "CAM_A/a.mp4", "size_bytes": 100, "sha256": "a" * 64},
                "offset_frames": 0,
                "drift_ppm": 0.0,
                "confidence_db": 20.0,
                "drift_status": "reference",
                "segments": [
                    {
                        "reference_start_frame": 0,
                        "offset_frames": 0,
                        "confidence_db": 20.0,
                        "status": "ok",
                    }
                ],
                "uncertain_ranges": [],
            },
            {
                "camera_id": "CAM_B",
                "source": {"relative_path": "CAM_B/b.mp4", "size_bytes": 200, "sha256": "b" * 64},
                "offset_frames": 12,
                "drift_ppm": 120.0,
                "confidence_db": 18.0,
                "drift_status": "estimated",
                "segments": [
                    {
                        "reference_start_frame": 0,
                        "offset_frames": 12,
                        "confidence_db": 18.0,
                        "status": "ok",
                    }
                ],
                "uncertain_ranges": [],
            },
        ],
    }


def test_verified_sync_map_accepts_four_cameras() -> None:
    payload = _payload()
    for camera_id, offset in (("CAM_C", 24), ("CAM_D", 36)):
        payload["cameras"].append(
            {
                "camera_id": camera_id,
                "source": {
                    "relative_path": f"{camera_id}/clip.mp4",
                    "size_bytes": 300,
                    "sha256": camera_id[-1].lower() * 64,
                },
                "offset_frames": offset,
                "drift_ppm": 80.0,
                "confidence_db": 17.0,
                "drift_status": "estimated",
                "segments": [
                    {
                        "reference_start_frame": 0,
                        "offset_frames": offset,
                        "confidence_db": 17.0,
                        "status": "ok",
                    }
                ],
                "uncertain_ranges": [],
            }
        )
    result = validate_verified_sync_map(payload)
    assert len(result["cameras"]) == 4


def test_valid_verified_sync_map_is_normalized_without_mutating_input() -> None:
    payload = _payload()
    before = deepcopy(payload)
    result = validate_verified_sync_map(payload)
    assert result["schema"] == SYNC_MAP_SCHEMA
    assert result["reference_camera"] == "CAM_A"
    assert result["automatic_timeline_alignment"] is False
    assert payload == before
    assert len(result["cameras"]) == 2


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda p: p.update(status="review_required"), "not verified"),
        (lambda p: p.update(source_policy="writable"), "read_only"),
        (lambda p: p.update(automatic_timeline_alignment=True), "disabled"),
        (lambda p: p["sequence_timebase"].update(fps_num=0), "positive rational"),
        (lambda p: p["cameras"][1].update(offset_frames=1.5), "integer"),
        (lambda p: p["cameras"][1]["source"].update(sha256="bad"), "SHA-256"),
        (
            lambda p: p["cameras"][1]["source"].update(relative_path="../secret.mp4"),
            "traversal-free",
        ),
        (lambda p: p["cameras"][1].update(uncertain_ranges=[{"start": 10}]), "uncertain ranges"),
        (
            lambda p: p["cameras"][1]["segments"][0].update(status="low_confidence"),
            "uncertain segment",
        ),
        (lambda p: p["cameras"][1].update(drift_status="review_required"), "drift is not verified"),
    ],
)
def test_unsafe_or_unverified_sync_map_is_rejected(mutate, message: str) -> None:
    payload = _payload()
    mutate(payload)
    with pytest.raises(MediaError, match=message):
        validate_verified_sync_map(payload)


def test_duplicate_camera_ids_are_rejected() -> None:
    payload = _payload()
    payload["cameras"][1]["camera_id"] = "CAM_A"
    with pytest.raises(MediaError, match="Duplicate camera"):
        validate_verified_sync_map(payload)


def test_reference_camera_must_be_present_and_zero_offset() -> None:
    payload = _payload()
    payload["cameras"][0]["offset_frames"] = 1
    with pytest.raises(MediaError, match="Reference camera"):
        validate_verified_sync_map(payload)


def test_nan_confidence_is_rejected() -> None:
    payload = _payload()
    payload["cameras"][1]["confidence_db"] = float("nan")
    with pytest.raises(MediaError, match="finite"):
        validate_verified_sync_map(payload)


def _sync_report_for_builder() -> dict[str, object]:
    return {
        "schema": "ai-editor-audio-sync/1",
        "status": "synchronized",
        "reference_camera": "CAM_A",
        "camera_count": 2,
        "pairs": [
            {
                "camera_a": "CAM_A",
                "camera_b": "CAM_B",
                "offset_frames": 12,
                "confidence_db": 18.0,
                "status": "ok",
                "needs_manual_review": False,
                "drift_ppm": 120.0,
                "drift_status": "estimated",
                "segments": [
                    {
                        "reference_start_seconds": 0.0,
                        "offset_frames": 12,
                        "confidence_db": 18.0,
                        "status": "ok",
                    },
                    {
                        "reference_start_seconds": 10.0,
                        "offset_frames": 13,
                        "confidence_db": 17.0,
                        "status": "ok",
                    },
                ],
                "uncertain_segments": [],
            }
        ],
        "sequence_fps": {"numerator": 25, "denominator": 1},
        "source_policy": "read_only",
        "automatic_timeline_alignment": False,
        "sync_mode": "windowed_multicam",
    }


def _manifest_for_builder(root) -> dict[str, object]:
    return {
        "schema": "source-manifest/1",
        "entries": [
            {
                "path": str(root / "CAM_A" / "a.mp4"),
                "size": 100,
                "sha256": "a" * 64,
            },
            {
                "path": str(root / "CAM_B" / "b.mp4"),
                "size": 200,
                "sha256": "b" * 64,
            },
        ],
    }


def test_builder_accepts_four_camera_sync_report_and_manifest(tmp_path) -> None:
    report = _sync_report_for_builder()
    report["camera_count"] = 4
    for camera_id, offset in (("CAM_C", 24), ("CAM_D", 36)):
        report["pairs"].append(
            {
                "camera_a": "CAM_A",
                "camera_b": camera_id,
                "offset_frames": offset,
                "confidence_db": 17.0,
                "status": "ok",
                "needs_manual_review": False,
                "drift_ppm": 80.0,
                "drift_status": "estimated",
                "segments": [
                    {
                        "reference_start_seconds": 0.0,
                        "offset_frames": offset,
                        "confidence_db": 17.0,
                        "status": "ok",
                    },
                    {
                        "reference_start_seconds": 10.0,
                        "offset_frames": offset,
                        "confidence_db": 17.0,
                        "status": "ok",
                    },
                ],
                "uncertain_segments": [],
            }
        )
    source_files = {
        "CAM_A": "CAM_A/a.mp4",
        "CAM_B": "CAM_B/b.mp4",
        "CAM_C": "CAM_C/c.mp4",
        "CAM_D": "CAM_D/d.mp4",
    }
    manifest = _manifest_for_builder(tmp_path / "source")
    for camera_id, filename in (("CAM_C", "c.mp4"), ("CAM_D", "d.mp4")):
        manifest["entries"].append(
            {
                "path": str(tmp_path / "source" / camera_id / filename),
                "size": 300,
                "sha256": camera_id[-1].lower() * 64,
            }
        )
    result = build_verified_sync_map(
        report,
        source_files=source_files,
        source_manifest=manifest,
        source_root=str(tmp_path / "source"),
    )
    assert len(result["cameras"]) == 4


def test_builder_binds_sync_result_to_source_manifest(tmp_path) -> None:
    root = tmp_path / "source"
    result = build_verified_sync_map(
        _sync_report_for_builder(),
        source_files={"CAM_A": "CAM_A/a.mp4", "CAM_B": "CAM_B/b.mp4"},
        source_manifest=_manifest_for_builder(root),
        source_root=str(root),
    )
    assert result["status"] == "verified"
    assert result["cameras"][0]["source"]["sha256"] == "a" * 64
    assert result["cameras"][1]["source"]["size_bytes"] == 200
    assert result["cameras"][1]["segments"][1]["reference_start_frame"] == 250


def test_builder_rejects_review_required_report(tmp_path) -> None:
    report = _sync_report_for_builder()
    report["status"] = "review_required"
    with pytest.raises(MediaError, match="manual review"):
        build_verified_sync_map(
            report,
            source_files={"CAM_A": "CAM_A/a.mp4", "CAM_B": "CAM_B/b.mp4"},
            source_manifest=_manifest_for_builder(tmp_path / "source"),
            source_root=str(tmp_path / "source"),
        )


def test_builder_rejects_missing_manifest_source(tmp_path) -> None:
    with pytest.raises(MediaError, match="absent from the SHA-256 manifest"):
        build_verified_sync_map(
            _sync_report_for_builder(),
            source_files={"CAM_A": "CAM_A/a.mp4", "CAM_B": "CAM_B/missing.mp4"},
            source_manifest=_manifest_for_builder(tmp_path / "source"),
            source_root=str(tmp_path / "source"),
        )


def test_builder_rejects_unknown_source_manifest_schema(tmp_path) -> None:
    manifest = _manifest_for_builder(tmp_path / "source")
    manifest["schema"] = "unknown/1"
    with pytest.raises(MediaError, match="manifest schema"):
        build_verified_sync_map(
            _sync_report_for_builder(),
            source_files={"CAM_A": "CAM_A/a.mp4", "CAM_B": "CAM_B/b.mp4"},
            source_manifest=manifest,
            source_root=str(tmp_path / "source"),
        )
