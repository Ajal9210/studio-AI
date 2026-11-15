from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import wedding_editor.analysis.quality as quality_module
import wedding_editor.analysis.runner as runner_module
import wedding_editor.analysis.sync_runner as sync_module
from wedding_editor.analysis.quality import score_documents
from wedding_editor.analysis.runner import run_scene_detection
from wedding_editor.analysis.scene_params import SceneParams
from wedding_editor.analysis.shots_io import ShotsDocument, write_shard
from wedding_editor.core.config import AppConfig
from wedding_editor.core.errors import MediaError
from wedding_editor.core.models import Shot
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.core.source_reader import SourceReader


def _record(media_id: str = "clip-1", relative_path: str = "cam-a/clip.mp4") -> dict[str, object]:
    return {
        "id": media_id,
        "relative_path": relative_path,
        "extension": ".mp4",
        "duration_seconds": "4.0",
        "sha256": None,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "25/1",
                "r_frame_rate": "25/1",
                "width": 1920,
                "height": 1080,
            }
        ],
    }


def _document(media_id: str = "clip-1", count: int = 2) -> ShotsDocument:
    shots = tuple(
        Shot(
            id=f"{media_id}-{index:04d}",
            media_id=media_id,
            start_frame=index * 50,
            end_frame=(index + 1) * 50,
        )
        for index in range(count)
    )
    return ShotsDocument(
        media_id=media_id,
        relative_path="cam-a/clip.mp4",
        fps_num=25,
        fps_den=1,
        duration_frames=count * 50,
        width=1920,
        height=1080,
        detector={"name": "ContentDetector", "params": {"frame_skip": 0}},
        library={"scenedetect": "0.7.3", "opencv": "runtime"},
        shots=shots,
    )


def _roots(tmp_path: Path) -> tuple[Path, Path, ProtectionPolicy, SafeWriter]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    return source, output, policy, SafeWriter(output)


def _write_index(path: Path, source: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        json.dumps(
            {"schema": "wedding-media-index/1", "source_root": str(source), "files": records}
        ),
        encoding="utf-8",
    )


def test_runner_processes_synthetic_index_and_merges_shards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, policy, writer = _roots(tmp_path)
    (source / "cam-a").mkdir()
    (source / "cam-a" / "clip.mp4").write_bytes(b"synthetic-placeholder")
    index = output / "media_index.json"
    _write_index(index, source, [_record()])
    expected = _document()
    monkeypatch.setattr(runner_module, "detect_shots", lambda *_args, **_kwargs: expected.shots)

    result = run_scene_detection(
        index, policy=policy, writer=writer, params=SceneParams(threshold=30, min_scene_len=10)
    )

    assert result == {"requested": 1, "completed": 1, "failed": []}
    assert (output / "shots" / "clip-1.json").is_file()
    assert (output / "shots.json").is_file()


def test_runner_reuses_valid_existing_shard_without_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, policy, writer = _roots(tmp_path)
    (source / "cam-a").mkdir()
    (source / "cam-a" / "clip.mp4").write_bytes(b"synthetic-placeholder")
    writer.ensure_dir("shots")
    write_shard(writer, _document())
    index = output / "media_index.json"
    _write_index(index, source, [_record()])
    monkeypatch.setattr(
        runner_module, "detect_shots", lambda *_args, **_kwargs: pytest.fail("must reuse shard")
    )

    result = run_scene_detection(
        index, policy=policy, writer=writer, params=SceneParams(threshold=30, min_scene_len=10)
    )

    assert result["completed"] == 1
    assert not result["failed"]
    assert (output / "shots.json").is_file()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"schema": "wrong", "source_root": "x", "files": []}, "schema"),
        ({"schema": "wedding-media-index/1", "source_root": "x", "files": []}, "no supported"),
        ({"schema": "wedding-media-index/1", "source_root": "x", "files": "bad"}, "must be a list"),
    ],
)
def test_runner_rejects_invalid_index_payload(
    tmp_path: Path, payload: dict[str, object], message: str
) -> None:
    source, output, policy, writer = _roots(tmp_path)
    index = output / "media_index.json"
    payload = {**payload, "source_root": str(source)}
    index.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(MediaError, match=message):
        run_scene_detection(
            index, policy=policy, writer=writer, params=SceneParams(threshold=30, min_scene_len=10)
        )


def test_runner_rejects_invalid_json_and_nonpositive_limit(tmp_path: Path) -> None:
    source, output, policy, writer = _roots(tmp_path)
    index = output / "media_index.json"
    index.write_text("{", encoding="utf-8")
    params = SceneParams(threshold=30, min_scene_len=10)
    with pytest.raises(MediaError, match="Unable to read"):
        run_scene_detection(index, policy=policy, writer=writer, params=params)
    _write_index(index, source, [_record()])
    with pytest.raises(ValueError, match="positive"):
        run_scene_detection(index, policy=policy, writer=writer, params=params, limit=0)


def test_runner_reports_bad_record_and_missing_source_without_merging(tmp_path: Path) -> None:
    source, output, policy, writer = _roots(tmp_path)
    bad_record = {"id": "bad", "relative_path": "bad.mp4", "extension": ".mp4", "streams": []}
    missing_record = _record("missing", "cam-z/missing.mp4")
    index = output / "media_index.json"
    _write_index(index, source, [bad_record, missing_record])

    result = run_scene_detection(
        index, policy=policy, writer=writer, params=SceneParams(threshold=30, min_scene_len=10)
    )

    assert result["requested"] == 2
    assert result["completed"] == 0
    assert len(result["failed"]) == 2
    assert not (output / "shots.json").exists()


def test_runner_captures_detector_error_and_never_overwrites_invalid_shard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, policy, writer = _roots(tmp_path)
    (source / "cam-a").mkdir()
    (source / "cam-a" / "clip.mp4").write_bytes(b"synthetic-placeholder")
    index = output / "media_index.json"
    params = SceneParams(threshold=30, min_scene_len=10)
    _write_index(index, source, [_record()])
    monkeypatch.setattr(
        runner_module,
        "detect_shots",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("synthetic detector failure")),
    )
    failed = run_scene_detection(index, policy=policy, writer=writer, params=params)
    assert "synthetic detector failure" in failed["failed"][0]["error"]

    writer.ensure_dir("shots")
    (output / "shots" / "clip-1.json").write_text("{invalid", encoding="utf-8")
    reused = run_scene_detection(index, policy=policy, writer=writer, params=params)
    assert reused["completed"] == 0
    assert "never overwritten" in reused["failed"][0]["error"]


def test_quality_scores_shot_midpoints_and_preserves_chronology(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _output, policy, _writer = _roots(tmp_path)
    clip = source / "clip.mp4"
    clip.write_bytes(b"synthetic-placeholder")
    document = _document(count=4)
    calls: list[int] = []

    class FakeCapture:
        def isOpened(self) -> bool:  # noqa: N802
            return True

        def set(self, _prop: int, frame: int) -> None:
            calls.append(frame)

        def read(self) -> tuple[bool, np.ndarray]:
            return True, np.full((8, 8, 3), 128, dtype=np.uint8)

        def release(self) -> None:
            calls.append(-1)

    monkeypatch.setattr(quality_module.cv2, "VideoCapture", lambda _path: FakeCapture())
    monkeypatch.setattr(
        quality_module,
        "score_frame",
        lambda _frame: {
            "sharpness": 0.5,
            "exposure": 0.8,
            "contrast": 0.4,
            "brightness": 128.0,
            "total": 0.6,
        },
    )

    result = score_documents(
        (document,), {"clip-1": clip}, policy=policy, reader=SourceReader(policy)
    )

    assert result["shot_count"] == 4
    assert result["selected_count"] == 3
    assert result["selected_shot_ids"] == [shot.id for shot in document.shots[1:]]
    assert calls == [24, 74, 124, 174, -1]


def test_quality_rejects_missing_and_non_source_paths(tmp_path: Path) -> None:
    _source, output, policy, _writer = _roots(tmp_path)
    document = _document()
    with pytest.raises(MediaError, match="missing"):
        score_documents((document,), {}, policy=policy, reader=SourceReader(policy))
    output_clip = output / "not-source.mp4"
    output_clip.write_bytes(b"synthetic-placeholder")
    with pytest.raises(MediaError, match="non-source"):
        score_documents(
            (document,), {"clip-1": output_clip}, policy=policy, reader=SourceReader(policy)
        )


def test_quality_releases_capture_on_open_and_decode_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _output, policy, _writer = _roots(tmp_path)
    clip = source / "clip.mp4"
    clip.write_bytes(b"synthetic-placeholder")
    document = _document(count=1)

    class ClosedCapture:
        released = False

        def isOpened(self) -> bool:  # noqa: N802
            return False

        def release(self) -> None:
            self.released = True

    closed = ClosedCapture()
    monkeypatch.setattr(quality_module.cv2, "VideoCapture", lambda _path: closed)
    with pytest.raises(MediaError, match="could not open"):
        score_documents((document,), {"clip-1": clip}, policy=policy, reader=SourceReader(policy))
    assert closed.released

    class BrokenCapture:
        released = False

        def isOpened(self) -> bool:  # noqa: N802
            return True

        def set(self, _prop: int, _frame: int) -> None:
            pass

        def read(self) -> tuple[bool, None]:
            return False, None

        def release(self) -> None:
            self.released = True

    broken = BrokenCapture()
    monkeypatch.setattr(quality_module.cv2, "VideoCapture", lambda _path: broken)
    with pytest.raises(MediaError, match="could not decode"):
        score_documents((document,), {"clip-1": clip}, policy=policy, reader=SourceReader(policy))
    assert broken.released


def test_quality_rejects_empty_documents_and_detects_source_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, _output, policy, _writer = _roots(tmp_path)
    clip = source / "clip.mp4"
    clip.write_bytes(b"synthetic-placeholder")
    empty = _document().model_copy(update={"shots": ()})

    class EmptyCapture:
        def isOpened(self) -> bool:  # noqa: N802
            return True

        def release(self) -> None:
            pass

    monkeypatch.setattr(quality_module.cv2, "VideoCapture", lambda _path: EmptyCapture())
    with pytest.raises(MediaError, match="No shots"):
        score_documents((empty,), {"clip-1": clip}, policy=policy, reader=SourceReader(policy))

    document = _document(count=1)

    class FakeCapture:
        def isOpened(self) -> bool:  # noqa: N802
            return True

        def set(self, _prop: int, _frame: int) -> None:
            pass

        def read(self) -> tuple[bool, np.ndarray]:
            return True, np.zeros((8, 8, 3), dtype=np.uint8)

        def release(self) -> None:
            pass

    monkeypatch.setattr(quality_module.cv2, "VideoCapture", lambda _path: FakeCapture())
    monkeypatch.setattr(quality_module, "score_frame", lambda _frame: {"total": 0.5})
    checks = iter([SimpleNamespace(sha256="before"), SimpleNamespace(sha256="after")])
    reader = SimpleNamespace(check=lambda _path: next(checks))
    with pytest.raises(MediaError, match="integrity changed"):
        score_documents((document,), {"clip-1": clip}, policy=policy, reader=reader)  # type: ignore[arg-type]


def test_sync_runner_reports_not_applicable_without_two_audio_cameras(tmp_path: Path) -> None:
    source, _output, policy, writer = _roots(tmp_path)
    config = AppConfig(source_roots=(source,), output_root=writer.root)
    report = sync_module.run_audio_sync(
        [], source_root=source, config=config, policy=policy, writer=writer
    )
    assert report["status"] == "not_applicable"
    assert report["camera_count"] == 0
    assert (writer.root / "sync_report.json").is_file()


def test_sync_runner_ignores_records_without_audio(tmp_path: Path) -> None:
    source, _output, policy, writer = _roots(tmp_path)
    config = AppConfig(source_roots=(source,), output_root=writer.root)
    report = sync_module.run_audio_sync(
        [_record()], source_root=source, config=config, policy=policy, writer=writer
    )
    assert report["status"] == "not_applicable"
    assert report["camera_count"] == 0


def test_sync_runner_rejects_unapproved_roots(tmp_path: Path) -> None:
    source, output, policy, _writer = _roots(tmp_path)
    unsafe_writer = SafeWriter(source / "unsafe-output")
    config = AppConfig(source_roots=(source,), output_root=output)
    with pytest.raises(MediaError, match="OUTPUT"):
        sync_module.run_audio_sync(
            [], source_root=source, config=config, policy=policy, writer=unsafe_writer
        )
    with pytest.raises((MediaError, FileNotFoundError)):
        sync_module.run_audio_sync(
            [], source_root=output, config=config, policy=policy, writer=SafeWriter(output)
        )


def test_sync_runner_extracts_synthetic_camera_audio_and_builds_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, _policy, _writer = _roots(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)
    writer = SafeWriter(output)
    records: list[dict[str, object]] = []
    for camera in ("cam-a", "cam-b"):
        folder = source / camera
        folder.mkdir()
        (folder / "clip.mp4").write_bytes(f"{camera}-synthetic".encode())
        record = _record(f"{camera}-id", f"{camera}/clip.mp4")
        record["streams"].append({"codec_type": "audio", "sample_rate": "16000"})  # type: ignore[union-attr]
        records.append(record)

    class FakePinned:
        root = tools

        def verify(self) -> None:
            return None

    class FakeEstimate:
        camera_a = "cam-a"
        camera_b = "cam-b"
        offset_frames = 3
        confidence_db = 12.5
        method = "synthetic_cross_correlation"
        status = "ok"
        needs_manual_review = False

    def fake_run_tool(_exe: Path, _args: list[str], **kwargs: object) -> SimpleNamespace:
        output_path = kwargs["output_path"]
        assert isinstance(output_path, Path)
        output_path.write_bytes(b"synthetic-wav-placeholder")
        return SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(sync_module, "load_pinned_tools", lambda _path: FakePinned())
    monkeypatch.setattr(sync_module, "run_tool", fake_run_tool)
    monkeypatch.setattr(
        sync_module.sf,
        "read",
        lambda _path, **_kwargs: (np.zeros(320, dtype=np.float32), 16000),
    )
    monkeypatch.setattr(
        sync_module, "estimate_audio_offset", lambda *_args, **_kwargs: FakeEstimate()
    )
    config = AppConfig(source_roots=(source,), output_root=output, tools_dir=tools)

    report = sync_module.run_audio_sync(
        records, source_root=source, config=config, policy=policy, writer=writer
    )

    assert report["status"] == "synchronized"
    assert report["camera_count"] == 2
    assert report["reference_camera"] == "cam-a"
    assert report["pairs"][0]["offset_frames"] == 3
    assert report["automatic_timeline_alignment"] is False
    assert (output / "sync_audio" / "cam-a-id.wav").is_file()
    assert (output / "sync_audio" / "cam-b-id.wav").is_file()
    assert (output / "sync_report.json").is_file()


def test_sync_runner_rejects_ffmpeg_failure_without_accepting_missing_wav(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, output, _policy, _writer = _roots(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output, tools_dir=tools)
    writer = SafeWriter(output)
    folder = source / "cam-a"
    folder.mkdir()
    (folder / "clip.mp4").write_bytes(b"synthetic-source")
    record = _record("cam-a-id", "cam-a/clip.mp4")
    record["streams"].append({"codec_type": "audio"})  # type: ignore[union-attr]
    record_b = _record("cam-b-id", "cam-b/clip.mp4")
    record_b["streams"].append({"codec_type": "audio"})  # type: ignore[union-attr]
    (source / "cam-b").mkdir()
    (source / "cam-b" / "clip.mp4").write_bytes(b"synthetic-source-b")

    class FakePinned:
        def verify(self) -> None:
            return None

    monkeypatch.setattr(sync_module, "load_pinned_tools", lambda _path: FakePinned())
    monkeypatch.setattr(
        sync_module,
        "run_tool",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=1, stderr="synthetic ffmpeg failure", stdout=""
        ),
    )
    config = AppConfig(source_roots=(source,), output_root=output, tools_dir=tools)
    with pytest.raises(MediaError, match="Audio ajratib olinmadi"):
        sync_module.run_audio_sync(
            [record, record_b], source_root=source, config=config, policy=policy, writer=writer
        )
