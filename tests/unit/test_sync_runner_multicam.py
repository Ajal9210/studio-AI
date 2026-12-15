from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from wedding_editor.analysis import sync_runner
from wedding_editor.core.config import AppConfig, SyncConfig
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import SafeWriter


def _record(media_id: str, camera: str) -> dict[str, object]:
    return {
        "id": media_id,
        "relative_path": f"{camera}/{media_id}.mp4",
        "extension": ".mp4",
        "duration_seconds": 10.0,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "duration": "10.0",
                "nb_frames": "250",
                "width": 1920,
                "height": 1080,
            },
            {
                "codec_type": "audio",
                "sample_rate": "48000",
                "channels": 2,
                "duration": "10.0",
            },
        ],
    }


def test_run_audio_sync_indexes_every_file_and_writes_absolute_placements(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = tmp_path / "source"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir()
    output = tmp_path / "output"
    output.mkdir()
    records = [
        _record("a1", "CAM_A"),
        _record("a2", "CAM_A"),
        _record("b1", "CAM_B"),
    ]
    original_hashes = {}
    for record in records:
        path = source / str(record["relative_path"])
        path.write_bytes(b"synthetic-source-media")
        original_hashes[path] = path.read_bytes()

    policy = build_policy(sources=(source,), output_root=output)
    config = AppConfig(sync=SyncConfig(drift_window_s=10.0, drift_step_s=5.0))
    writer = SafeWriter(output / "sync-run")
    writer.ensure_root(fresh=True)

    class FakeReader:
        def __init__(self, _policy) -> None:
            pass

        def check(self, _path: Path):
            return SimpleNamespace(sha256="stable", size=123, mtime_ns=456)

    class FakePinnedTools:
        def verify(self) -> None:
            return None

    def fake_run_tool(*_args, output_path: Path, **_kwargs):
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    offsets = {
        ("a1", "a2"): 100,
        ("a1", "b1"): 20,
        ("a2", "b1"): -80,
    }

    def fake_estimate(media_a, media_b, *_args, **_kwargs):
        offset = offsets[(media_a, media_b)]
        return SimpleNamespace(
            camera_a=media_a,
            camera_b=media_b,
            offset_frames=offset,
            offset_seconds=offset / 25,
            confidence_db=16.0,
            method="synthetic",
            status="ok",
            needs_manual_review=False,
        )

    class FakeStableDrift:
        status = "stable"

        def to_dict(self):
            return {
                "status": "stable",
                "drift_ppm": 0.0,
                "max_fit_residual_seconds": 0.0,
                "windows": [],
                "reason": None,
            }

    drift_calls: list[dict[str, object]] = []

    def fake_stable_drift(*_args, **kwargs):
        drift_calls.append(kwargs)
        return FakeStableDrift()

    monkeypatch.setattr(sync_runner, "estimate_audio_drift", fake_stable_drift)
    monkeypatch.setattr(sync_runner, "SourceReader", FakeReader)
    monkeypatch.setattr(sync_runner, "load_pinned_tools", lambda _path: FakePinnedTools())
    monkeypatch.setattr(sync_runner, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_runner.sf,
        "read",
        lambda *_args, **_kwargs: (np.ones(16000, dtype=np.float32), 16000),
    )
    monkeypatch.setattr(sync_runner, "estimate_audio_offset", fake_estimate)

    report = sync_runner.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=writer,
    )

    assert report["status"] == "synchronized"
    assert report["file_count"] == 3
    assert report["timeline_plan_generated"] is True
    assert report["timeline_alignment_applied"] is False
    assert {
        item["media_id"]: item["offset_frames"] for item in report["files"]
    } == {"a1": 0, "a2": 100, "b1": 20}
    assert len({item["track"] for item in report["files"]}) == 3
    saved = json.loads((writer.root / "sync_report.json").read_text(encoding="utf-8"))
    assert saved["schema"] == "studio-ai-multicam-sync/2"
    assert report["pairs"][0]["drift"]["status"] == "stable"
    assert drift_calls
    assert all(call["window_seconds"] == 10.0 for call in drift_calls)
    assert all(call["step_seconds"] == 5.0 for call in drift_calls)
    assert {path: path.read_bytes() for path in original_hashes} == original_hashes

    drift_writer = SafeWriter(output / "sync-drift-run")
    drift_writer.ensure_root(fresh=True)

    class FakeDrift:
        status = "drift_detected"

        def to_dict(self):
            return {
                "status": "drift_detected",
                "drift_ppm": 240.0,
                "reason": "synthetic variable clock drift",
                "windows": [],
            }

    monkeypatch.setattr(sync_runner, "estimate_audio_drift", lambda *_args, **_kwargs: FakeDrift())
    drift_report = sync_runner.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=drift_writer,
    )
    assert drift_report["status"] == "review_required"
    assert drift_report["timeline_plan_generated"] is False
    assert drift_report["timeline_alignment_applied"] is False
    assert any(
        pair["drift"]["status"] == "drift_detected"
        for pair in drift_report["pairs"]
    )
    assert {path: path.read_bytes() for path in original_hashes} == original_hashes

    short_writer = SafeWriter(output / "sync-short-drift-run")
    short_writer.ensure_root(fresh=True)

    class FakeInsufficientDrift:
        status = "insufficient_data"

        def to_dict(self):
            return {
                "status": "insufficient_data",
                "reason": "synthetic overlap too short",
                "windows": [],
            }

    monkeypatch.setattr(
        sync_runner,
        "estimate_audio_drift",
        lambda *_args, **_kwargs: FakeInsufficientDrift(),
    )
    short_report = sync_runner.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=short_writer,
    )
    assert short_report["status"] == "review_required"
    assert short_report["timeline_plan_generated"] is False
    assert any(
        pair["drift"]["status"] == "insufficient_data"
        for pair in short_report["pairs"]
    )
    assert {path: path.read_bytes() for path in original_hashes} == original_hashes

def test_run_audio_sync_blocks_export_when_any_video_has_no_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source = tmp_path / "source"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir()
    output = tmp_path / "output"
    output.mkdir()
    records = [_record("a1", "CAM_A"), _record("b1", "CAM_B")]
    silent = _record("silent", "CAM_B")
    silent["streams"] = [silent["streams"][0]]
    for record in [*records, silent]:
        (source / str(record["relative_path"])).write_bytes(b"source")

    policy = build_policy(sources=(source,), output_root=output)
    writer = SafeWriter(output / "sync-run")
    writer.ensure_root(fresh=True)

    class FakeReader:
        def __init__(self, _policy) -> None:
            pass

        def check(self, _path: Path):
            return SimpleNamespace(sha256="stable", size=123, mtime_ns=456)

    class FakePinnedTools:
        def verify(self) -> None:
            return None

    def fake_run_tool(*_args, output_path: Path, **_kwargs):
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(sync_runner, "SourceReader", FakeReader)
    monkeypatch.setattr(sync_runner, "load_pinned_tools", lambda _path: FakePinnedTools())
    monkeypatch.setattr(sync_runner, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_runner.sf,
        "read",
        lambda *_args, **_kwargs: (np.ones(16000, dtype=np.float32), 16000),
    )
    monkeypatch.setattr(
        sync_runner,
        "estimate_audio_offset",
        lambda media_a, media_b, *_args, **_kwargs: SimpleNamespace(
            camera_a=media_a,
            camera_b=media_b,
            offset_frames=20,
            offset_seconds=0.8,
            confidence_db=16.0,
            method="synthetic",
            status="ok",
            needs_manual_review=False,
        ),
    )

    report = sync_runner.run_audio_sync(
        [*records, silent],
        source_root=source,
        config=AppConfig(),
        policy=policy,
        writer=writer,
    )

    assert report["status"] == "review_required"
    assert report["timeline_plan_generated"] is False
    assert report["excluded_files"][0]["media_id"] == "silent"
    assert report["excluded_files"][0]["reason"] == "no_audio_stream_for_sync"
