from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np

import wedding_editor.analysis.sync_runner as sync_module
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter


def test_sync_runner_routes_four_cameras_through_windowed_sync(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    records: list[dict[str, object]] = []
    for camera in ("cam-a", "cam-b", "cam-c", "cam-d"):
        folder = source / camera
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(f"{camera}-synthetic".encode())
        records.append(
            {
                "id": f"{camera}-id",
                "relative_path": f"{camera}/clip.mp4",
                "extension": ".mp4",
                "duration_seconds": "5.0",
                "sha256": None,
                "size_bytes": len(f"{camera}-synthetic".encode()),
                "streams": [
                    {
                        "codec_type": "video",
                        "avg_frame_rate": "25/1",
                        "width": 1920,
                        "height": 1080,
                    },
                    {"codec_type": "audio", "sample_rate": "16000"},
                ],
            }
        )

    class FakePinned:
        def verify(self) -> None:
            return None

    def camera_result(camera_id: str, offset: int) -> SimpleNamespace:
        segment = SimpleNamespace(
            reference_start_seconds=0.0,
            offset_seconds=offset / 25.0,
            offset_frames=offset,
            confidence_db=20.0,
            status="ok",
        )
        return SimpleNamespace(
            camera_id=camera_id,
            offset_seconds=offset / 25.0,
            offset_frames=offset,
            confidence_db=20.0,
            drift_ppm=0.0,
            drift_status="estimated",
            status="ok",
            segments=(segment,),
        )

    multicam_result = SimpleNamespace(
        cameras=(
            camera_result("cam-b", 6),
            camera_result("cam-c", 12),
            camera_result("cam-d", 18),
        )
    )

    def fake_run_tool(_exe: Path, _args: list[str], **kwargs: object) -> SimpleNamespace:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    def fake_estimate(audio_by_camera: dict[str, np.ndarray], **_kwargs: object):
        assert set(audio_by_camera) == {"cam-a", "cam-b", "cam-c", "cam-d"}
        return multicam_result

    monkeypatch.setattr(sync_module, "load_pinned_tools", lambda _path: FakePinned())
    monkeypatch.setattr(sync_module, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_module.sf,
        "read",
        lambda *_args, **_kwargs: (np.ones(16_000 * 5, dtype=np.float32), 16_000),
    )
    monkeypatch.setattr(sync_module, "estimate_multicam_sync", fake_estimate)

    policy = ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)
    writer = SafeWriter(output)
    config = AppConfig(source_roots=(source,), output_root=output, tools_dir=tools)

    report = sync_module.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=writer,
    )

    assert report["sync_mode"] == "windowed_multicam"
    assert report["camera_count"] == 4
    assert report["status"] == "synchronized"
    assert len(report["pairs"]) == 3
    assert report["automatic_timeline_alignment"] is False


def test_sync_runner_exports_windowed_drift_and_uncertain_segments(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    tools = tmp_path / "tools"
    source.mkdir()
    output.mkdir()
    tools.mkdir()
    records: list[dict[str, object]] = []
    for camera in ("cam-a", "cam-b"):
        folder = source / camera
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(f"{camera}-synthetic".encode())
        records.append(
            {
                "id": f"{camera}-id",
                "relative_path": f"{camera}/clip.mp4",
                "extension": ".mp4",
                "duration_seconds": "5.0",
                "sha256": None,
                "size_bytes": len(f"{camera}-synthetic".encode()),
                "streams": [
                    {
                        "codec_type": "video",
                        "avg_frame_rate": "25/1",
                        "width": 1920,
                        "height": 1080,
                    },
                    {"codec_type": "audio", "sample_rate": "16000"},
                ],
            }
        )

    class FakePinned:
        def verify(self) -> None:
            return None

    segment = SimpleNamespace(
        reference_start_seconds=30.0,
        offset_seconds=0.52,
        offset_frames=13,
        confidence_db=4.2,
        status="low_confidence",
    )
    camera_result = SimpleNamespace(
        camera_id="cam-b",
        offset_seconds=0.52,
        offset_frames=13,
        confidence_db=4.2,
        drift_ppm=125.0,
        drift_status="estimated",
        status="low_confidence",
        segments=(segment,),
    )
    multicam_result = SimpleNamespace(cameras=(camera_result,))

    def fake_run_tool(_exe: Path, _args: list[str], **kwargs: object) -> SimpleNamespace:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"synthetic-wav")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(sync_module, "load_pinned_tools", lambda _path: FakePinned())
    monkeypatch.setattr(sync_module, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_module.sf,
        "read",
        lambda *_args, **_kwargs: (np.ones(16_000 * 5, dtype=np.float32), 16_000),
    )
    monkeypatch.setattr(
        sync_module,
        "estimate_multicam_sync",
        lambda *_args, **_kwargs: multicam_result,
    )

    policy = ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)
    writer = SafeWriter(output)
    config = AppConfig(source_roots=(source,), output_root=output, tools_dir=tools)

    report = sync_module.run_audio_sync(
        records,
        source_root=source,
        config=config,
        policy=policy,
        writer=writer,
    )

    pair = report["pairs"][0]
    assert report["sync_mode"] == "windowed_multicam"
    assert report["status"] == "review_required"
    assert pair["drift_ppm"] == 125.0
    assert pair["drift_status"] == "estimated"
    assert pair["segments"][0]["reference_start_seconds"] == 30.0
    assert len(pair["uncertain_segments"]) == 1
    assert report["automatic_timeline_alignment"] is False
