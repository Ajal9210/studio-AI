from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from wedding_editor.analysis.media_model import build_media_file
from wedding_editor.analysis.runner import run_scene_detection
from wedding_editor.analysis.scene_detector import detect_shots
from wedding_editor.analysis.scene_params import SceneParams
from wedding_editor.analysis.shots_io import ShotsDocument, merge_shards, read_shard, write_shard
from wedding_editor.analysis.timebase import (
    duration_frames_from,
    frame_to_seconds,
    normalize_rational,
    seconds_to_frame,
)
from wedding_editor.core.errors import MediaError, WriteDeniedError
from wedding_editor.core.models import Shot
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter


def test_normalize_rational_reduces_and_preserves_ntsc() -> None:
    assert normalize_rational("50000/1000") == (50, 1)
    assert normalize_rational("25000/1000") == (25, 1)
    assert normalize_rational("30000/1001") == (30000, 1001)


@pytest.mark.parametrize("value", ["0/0", "0/1", "-25/1", "bad"])
def test_normalize_rational_rejects_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        normalize_rational(value)


def test_seconds_frame_round_trip_large_range() -> None:
    for frame in (0, 1, 25, 447, 1203, 1_573_400):
        seconds = frame_to_seconds(frame, 50, 1)
        assert seconds_to_frame(seconds, 50, 1) == frame


def test_seconds_to_frame_uses_exact_ntsc_fraction() -> None:
    assert seconds_to_frame(Fraction(1001, 30000), 30000, 1001) == 1


def test_duration_frames_prefers_nb_frames() -> None:
    assert (
        duration_frames_from(fps_num=50, fps_den=1, duration_seconds="2.0", nb_frames="101") == 101
    )


def test_duration_frames_uses_duration_ts_and_time_base() -> None:
    assert (
        duration_frames_from(
            fps_num=50, fps_den=1, duration_seconds="2", time_base="1/50", duration_ts="100"
        )
        == 100
    )


def test_duration_frames_can_use_duration_ts_without_seconds() -> None:
    assert duration_frames_from(fps_num=25, fps_den=1, time_base="1/50", duration_ts="100") == 50


def test_duration_frames_falls_back_to_duration_and_fps() -> None:
    assert duration_frames_from(fps_num=50, fps_den=1, duration_seconds="2.5") == 125


def test_build_media_file_from_ingest_record() -> None:
    record = {
        "id": "media123",
        "relative_path": "100CANON/clip.mp4",
        "duration_seconds": "10.0",
        "sha256": None,
        "streams": [
            {
                "codec_type": "video",
                "avg_frame_rate": "50000/1000",
                "r_frame_rate": "50/1",
                "width": 1920,
                "height": 1080,
            }
        ],
    }
    media = build_media_file(record)
    assert (media.fps_num, media.fps_den) == (50, 1)
    assert media.duration_frames == 500
    assert media.camera == "100CANON"


def _document(media_id: str = "media123") -> ShotsDocument:
    return ShotsDocument(
        media_id=media_id,
        relative_path="camera/clip.mp4",
        fps_num=50,
        fps_den=1,
        duration_frames=100,
        width=1920,
        height=1080,
        detector={"name": "ContentDetector", "params": {"frame_skip": 0}},
        library={"scenedetect": "0.7.3", "opencv": "runtime"},
        shots=(
            Shot(id=f"{media_id}-0000", media_id=media_id, start_frame=0, end_frame=40),
            Shot(id=f"{media_id}-0001", media_id=media_id, start_frame=40, end_frame=100),
        ),
    )


def test_shots_document_accepts_contiguous_half_open_ranges() -> None:
    _document().validate_invariants()


def test_shots_document_rejects_gap() -> None:
    document = _document().model_copy(
        update={
            "shots": (
                Shot(id="media123-0000", media_id="media123", start_frame=0, end_frame=39),
                Shot(id="media123-0001", media_id="media123", start_frame=40, end_frame=100),
            )
        }
    )
    with pytest.raises(MediaError):
        document.validate_invariants()


def test_shots_document_rejects_wrong_final_boundary() -> None:
    document = _document().model_copy(update={"duration_frames": 101})
    with pytest.raises(MediaError):
        document.validate_invariants()


def test_shots_document_rejects_wrong_media_id() -> None:
    document = _document().model_copy(
        update={"shots": (Shot(id="other-0000", media_id="other", start_frame=0, end_frame=100),)}
    )
    with pytest.raises(MediaError):
        document.validate_invariants()


def test_shard_round_trip_and_merge(tmp_path: Path) -> None:
    root = tmp_path / "output"
    root.mkdir()
    writer = SafeWriter(root)
    writer.ensure_dir("shots")
    document = _document()
    write_shard(writer, document)
    assert read_shard(writer, "media123").media_id == "media123"
    merged = merge_shards(writer, ("media123",))
    assert merged.name == "shots.json"


def test_shard_never_overwrites_existing_file(tmp_path: Path) -> None:
    root = tmp_path / "output"
    root.mkdir()
    writer = SafeWriter(root)
    writer.ensure_dir("shots")
    document = _document()
    write_shard(writer, document)
    with pytest.raises(WriteDeniedError):
        write_shard(writer, document)


def test_shard_path_rejects_path_traversal() -> None:
    from wedding_editor.analysis.shots_io import shard_relative_path

    with pytest.raises(MediaError):
        shard_relative_path("../outside")


def test_scene_params_forbid_frame_skip() -> None:
    with pytest.raises(ValueError):
        SceneParams(threshold=30.0, min_scene_len=20, frame_skip=1)


def test_scene_params_require_opening_scene() -> None:
    with pytest.raises(ValueError):
        SceneParams(threshold=30.0, min_scene_len=20, start_in_scene=False)


def test_scene_params_accept_v1_defaults() -> None:
    params = SceneParams(threshold=30.0, min_scene_len=20)
    assert params.frame_skip == 0
    assert params.start_in_scene is True


def test_shots_schema_is_versioned() -> None:
    payload = _document().model_dump(by_alias=True)
    payload["schema"] = "wedding-shots/999"
    document = ShotsDocument.model_validate(payload)
    with pytest.raises(MediaError):
        document.validate_invariants()


def test_policy_prevents_output_writer_from_targeting_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    assert policy.role_of(source / "clip.mp4").value == "source"
    with pytest.raises(WriteDeniedError):
        policy.assert_writable(source / "blocked.txt")


def test_runner_rejects_writer_outside_output_before_reading_index(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    unsafe_writer = SafeWriter(source / "not-output")
    with pytest.raises(MediaError):
        run_scene_detection(
            tmp_path / "does-not-exist.json",
            policy=policy,
            writer=unsafe_writer,
            params=SceneParams(threshold=30.0, min_scene_len=20),
        )


def test_scene_detector_uses_exact_fps_and_safe_defaults(tmp_path: Path, monkeypatch) -> None:
    from types import SimpleNamespace

    import wedding_editor.analysis.scene_detector as detector_module
    from wedding_editor.core.models import MediaFile

    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "clip.mp4"
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    media = MediaFile(
        id="clip123",
        path="clip.mp4",
        camera="camera",
        fps_num=50,
        fps_den=1,
        width=1920,
        height=1080,
        duration_frames=100,
    )
    calls: dict[str, object] = {}

    class FakeVideo:
        def close(self) -> None:
            calls["closed"] = True

    class FakeManager:
        def add_detector(self, detector) -> None:
            calls["detector"] = detector

        def detect_scenes(self, video, **kwargs) -> None:
            calls["detect_kwargs"] = kwargs

        def get_scene_list(self, *, start_in_scene: bool):
            calls["start_in_scene"] = start_in_scene
            return [(SimpleNamespace(frame_num=0), SimpleNamespace(frame_num=100))]

    class FakeReader:
        def check(self, path):
            calls.setdefault("hash_checks", 0)
            calls["hash_checks"] = int(calls["hash_checks"]) + 1
            return SimpleNamespace(sha256="same", mtime_ns=1)

    def fake_open_video(path, *, framerate, backend):
        calls["fps"] = framerate
        calls["backend"] = backend
        return FakeVideo()

    monkeypatch.setattr(detector_module, "SceneManager", FakeManager)
    monkeypatch.setattr(detector_module, "open_video", fake_open_video)
    shots = detect_shots(
        clip,
        media,
        SceneParams(threshold=30.0, min_scene_len=20),
        policy=policy,
        source_reader=FakeReader(),
    )
    assert len(shots) == 1
    assert (shots[0].start_frame, shots[0].end_frame) == (0, 100)
    assert calls["fps"] == Fraction(50, 1)
    assert calls["backend"] == "opencv"
    assert calls["detect_kwargs"] == {
        "frame_skip": 0,
        "show_progress": False,
    }
    assert calls["start_in_scene"] is True
    assert calls["hash_checks"] == 2
    assert calls["closed"] is True
