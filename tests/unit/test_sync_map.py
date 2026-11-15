from __future__ import annotations

from copy import deepcopy

import pytest

from wedding_editor.analysis.sync_map import (
    SYNC_MAP_SCHEMA,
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
