from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from wedding_editor.core.errors import WriteDeniedError
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import FileDigest
from wedding_editor.render.executor import execute_render_job
from wedding_editor.render.plan import (
    RenderAudioInput,
    RenderInput,
    RenderJob,
    RenderPlan,
    ResolvedAudioAsset,
    ResolvedAudioStream,
)
from wedding_editor.render.presets import RenderTarget
from wedding_editor.render.progress import (
    RenderCancellationToken,
    RenderCancelledError,
    RenderJobLifecycle,
    RenderJobState,
)


def _fixture(tmp_path: Path, *, source_hash: str = "a" * 64):
    source_root = tmp_path / "source"
    output_root = tmp_path / "output"
    tools_root = tmp_path / "tools"
    source_root.mkdir()
    output_root.mkdir()
    tools_root.mkdir()
    source = source_root / "camera.mp4"
    source.write_bytes(b"synthetic-source-only")
    policy = build_policy(
        sources=(source_root,),
        output_root=output_root,
        tools_dir=tools_root,
    )
    render_input = RenderInput(
        clip_id="clip-1",
        media_id="media-1",
        source_path=str(source),
        source_sha256=source_hash,
        video_stream_id="v:0",
        source_in_frames=0,
        source_out_frames=100,
        source_fps_num=25,
        source_fps_den=1,
        record_in_frames=0,
        record_out_frames=100,
    )
    plan = RenderPlan(
        profile_id="wedding_cinematic",
        preset_id="h264_delivery",
        target=RenderTarget(
            profile_id="wedding_cinematic",
            width=1920,
            height=1080,
            fps_num=25,
            fps_den=1,
        ),
        sequence_fps_num=25,
        sequence_fps_den=1,
        total_frames=100,
        inputs=(render_input,),
    )
    job = RenderJob(
        job_id="synthetic_job_01",
        plan=plan,
        output_path=str(output_root / "synthetic.mp4"),
    )
    pinned = SimpleNamespace(
        root=tools_root,
        version="synthetic-ffmpeg-9.0.2",
        binary=lambda name: SimpleNamespace(path=tools_root / name),
    )
    return source, output_root, tools_root, policy, job, pinned


def _probe_payload(*, frame_count: int = 100, duration: str = "4.0", include_audio: bool = False):
    streams = [
        {
            "codec_type": "video",
            "codec_name": "h264",
            "width": 1920,
            "height": 1080,
            "avg_frame_rate": "25/1",
            "nb_read_frames": str(frame_count),
            "pix_fmt": "yuv420p",
            "color_primaries": "bt709",
            "color_transfer": "bt709",
            "color_space": "bt709",
            "color_range": "tv",
        }
    ]
    if include_audio:
        streams.append(
            {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000", "channels": 2}
        )
    return {"format": {"duration": duration}, "streams": streams}


def _run_success(source: Path, *, changed_after_render: bool = False):
    calls: list[tuple[Path, list[str], dict[str, object]]] = []
    checks = 0

    class FakeReader:
        def __init__(self, _policy: object) -> None:
            pass

        def check(self, path: Path) -> FileDigest:
            nonlocal checks
            checks += 1
            digest = "b" * 64 if changed_after_render and checks >= 2 else "a" * 64
            return FileDigest(
                path=str(path),
                size=21,
                mtime_ns=1,
                sha256=digest,
            )

    def runner(executable: Path, args: list[str], **kwargs: object):
        calls.append((executable, args, kwargs))
        if executable.name.casefold().startswith("ffmpeg"):
            output = kwargs["output_path"]
            assert isinstance(output, Path)
            output.write_bytes(b"synthetic-rendered-output")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(_probe_payload()),
            stderr="",
        )

    return runner, FakeReader, calls


def test_executor_maps_music_input_and_verifies_audio_output(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    music = source.parent / "music.wav"
    music.write_bytes(b"synthetic-music-source")
    music_asset = ResolvedAudioAsset(
        media_id="music-1",
        source_path=str(music),
        sha256="a" * 64,
        audio_streams=(
            ResolvedAudioStream(
                stream_id="a:0",
                sample_rate=48000,
                channels=2,
                duration_samples=48000,
            ),
        ),
    )
    audio_input = RenderAudioInput(
        clip_id="music-clip",
        media_id="music-1",
        input_index=1,
        stream_id="a:0",
        role="MUSIC",
        source_in_samples=0,
        source_out_samples=48000,
        source_duration_samples=48000,
        source_sample_rate=48000,
        record_in_frames=0,
        record_out_frames=100,
        gain_db=-12.0,
    )
    plan = job.plan.model_copy(
        update={"audio_assets": (music_asset,), "audio_inputs": (audio_input,)}
    )
    audio_job = job.model_copy(update={"plan": plan, "job_id": "synthetic_audio_job"})
    calls = []

    class FakeReader:
        def __init__(self, _policy: object) -> None:
            pass

        def check(self, path: Path) -> FileDigest:
            return FileDigest(path=str(path), size=21, mtime_ns=1, sha256="a" * 64)

    def runner(executable: Path, args: list[str], **kwargs: object):
        calls.append((executable, args, kwargs))
        if executable.name.casefold().startswith("ffmpeg"):
            Path(kwargs["output_path"]).write_bytes(b"synthetic-audio-render")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(_probe_payload(include_audio=True)),
            stderr="",
        )

    result = execute_render_job(
        audio_job,
        policy,
        runner=runner,
        reader_factory=FakeReader,
        pinned_loader=lambda _root: pinned,
    )

    ffmpeg_args = calls[0][1]
    assert ffmpeg_args.count("-i") == 2
    assert (
        "[1:a:0]atrim=start_sample=0:end_sample=48000"
        in ffmpeg_args[ffmpeg_args.index("-filter_complex") + 1]
    )
    assert "-map" in ffmpeg_args and "[aout]" in ffmpeg_args
    assert "-an" not in ffmpeg_args
    assert calls[0][2]["input_paths"] == [source, music]
    receipt = json.loads(result.receipt_path.read_text(encoding="utf-8"))
    assert receipt["audio_included"] is True
    assert len(receipt["source_files"]) == 2


def test_executor_runs_pinned_tools_and_commits_receipt_only_after_qc(tmp_path: Path):
    source, _output_root, _tools_root, policy, job, pinned = _fixture(tmp_path)
    original = source.read_bytes()
    runner, reader, calls = _run_success(source)
    lifecycle = RenderJobLifecycle()
    updates = []

    result = execute_render_job(
        job,
        policy,
        runner=runner,
        reader_factory=reader,
        pinned_loader=lambda _root: pinned,
        lifecycle=lifecycle,
        progress_callback=updates.append,
    )

    assert lifecycle.state is RenderJobState.COMPLETED
    assert updates[-1].percent == 100.0
    assert result.output_path.is_file()
    assert result.receipt_path.is_file()
    receipt = json.loads(result.receipt_path.read_text(encoding="utf-8"))
    assert receipt["schema"] == "karimov-render-receipt/1"
    assert receipt["qc"] == {"passed": True, "issues": []}
    assert receipt["source_files"][0]["sha256"] == "a" * 64
    assert result.frame_count == 100
    assert source.read_bytes() == original
    assert len(calls) == 2
    ffmpeg_args = calls[0][1]
    assert "-n" in ffmpeg_args
    assert ffmpeg_args[ffmpeg_args.index("-progress") + 1] == "pipe:1"
    assert "-nostats" in ffmpeg_args
    assert "-y" not in ffmpeg_args
    assert ffmpeg_args[ffmpeg_args.index("-i") + 1].casefold() == str(source).casefold()
    assert ffmpeg_args[ffmpeg_args.index("-map") + 1] == "[vout]"
    assert "-an" in ffmpeg_args
    assert calls[0][2]["input_paths"] == [source]
    assert calls[1][2]["input_paths"] == [result.output_path]


def test_executor_rejects_source_hash_mismatch_before_starting_tools(tmp_path: Path):
    _source, _out, _tools, policy, job, pinned = _fixture(tmp_path, source_hash="c" * 64)
    runner, reader, calls = _run_success(_source)

    with pytest.raises(RuntimeError, match="SHA-256"):
        execute_render_job(
            job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []


def test_executor_rejects_output_outside_output_root_and_existing_output(tmp_path: Path):
    _source, output_root, _tools, policy, job, pinned = _fixture(tmp_path)
    outside = job.model_copy(update={"output_path": str(tmp_path / "outside.mp4")})
    runner, reader, calls = _run_success(_source)
    with pytest.raises(WriteDeniedError):
        execute_render_job(
            outside,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []

    job.output_path and Path(job.output_path).write_bytes(b"existing")
    with pytest.raises(FileExistsError, match="no-clobber"):
        execute_render_job(
            job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []
    assert output_root.joinpath("synthetic.mp4").read_bytes() == b"existing"


def test_executor_does_not_commit_receipt_after_ffmpeg_failure(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    _runner, reader, calls = _run_success(source)

    def fail_render(executable: Path, args: list[str], **kwargs: object):
        calls.append((executable, args, kwargs))
        return SimpleNamespace(returncode=1, stdout="", stderr="synthetic failure")

    with pytest.raises(RuntimeError, match="FFmpeg render failed"):
        execute_render_job(
            job,
            policy,
            runner=fail_render,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert not (Path(job.output_path).parent / "render-receipts").exists()


def test_executor_detects_source_change_and_never_commits_receipt(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    runner, reader, _calls = _run_success(source, changed_after_render=True)

    with pytest.raises(RuntimeError, match="Source integrity changed"):
        execute_render_job(
            job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert not (Path(job.output_path).parent / "render-receipts").exists()


def test_executor_rejects_bad_qc_and_unexpected_audio(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    _runner, reader, _calls = _run_success(source)

    def bad_qc(executable: Path, args: list[str], **kwargs: object):
        if executable.name.casefold().startswith("ffmpeg"):
            Path(kwargs["output_path"]).write_bytes(b"synthetic-render")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(_probe_payload(frame_count=95)),
            stderr="",
        )

    with pytest.raises(RuntimeError, match="failed technical QC"):
        execute_render_job(
            job,
            policy,
            runner=bad_qc,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert not (Path(job.output_path).parent / "render-receipts").exists()

    audio_payload = _probe_payload()
    audio_payload["streams"].append(
        {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000", "channels": 2}
    )

    def unexpected_audio(executable: Path, args: list[str], **kwargs: object):
        if executable.name.casefold().startswith("ffmpeg"):
            Path(kwargs["output_path"]).write_bytes(b"synthetic-render")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        return SimpleNamespace(returncode=0, stdout=json.dumps(audio_payload), stderr="")

    audio_output = Path(job.output_path).with_name("synthetic-audio.mp4")
    audio_job = job.model_copy(
        update={"job_id": "synthetic_job_audio", "output_path": str(audio_output)}
    )
    with pytest.raises(RuntimeError, match="must not produce an audio stream"):
        execute_render_job(
            audio_job,
            policy,
            runner=unexpected_audio,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    audio_receipt = Path(job.output_path).parent / "render-receipts" / "synthetic_job_audio.json"
    assert not audio_receipt.exists()


def test_executor_rejects_unsafe_job_id(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    unsafe = job.model_copy(update={"job_id": "../bad"})
    runner, reader, calls = _run_success(source)
    with pytest.raises(ValueError, match="job_id"):
        execute_render_job(
            unsafe,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []


def test_executor_rejects_plan_target_fps_mismatch_before_tools(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    wrong_target = job.plan.target.model_copy(update={"fps_num": 30})
    wrong_plan = job.plan.model_copy(update={"target": wrong_target})
    wrong_job = job.model_copy(update={"plan": wrong_plan})
    runner, reader, calls = _run_success(source)

    with pytest.raises(ValueError, match="FPS"):
        execute_render_job(
            wrong_job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []


def test_executor_rejects_receipt_collision_before_render(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    receipt_dir = Path(job.output_path).parent / "render-receipts"
    receipt_dir.mkdir()
    receipt = receipt_dir / f"{job.job_id}.json"
    receipt.write_text("preserve-existing-receipt", encoding="utf-8")
    runner, reader, calls = _run_success(source)

    with pytest.raises(FileExistsError, match="receipt already exists"):
        execute_render_job(
            job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []
    assert receipt.read_text(encoding="utf-8") == "preserve-existing-receipt"


def test_executor_requires_pinned_tools_directory(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    unpinned_policy = build_policy(
        sources=policy.sources,
        output_root=policy.output_root,
    )
    runner, reader, calls = _run_success(source)

    with pytest.raises(PermissionError, match="Pinned tools directory"):
        execute_render_job(
            job,
            unpinned_policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
        )
    assert calls == []


def test_executor_records_preflight_cancellation_without_starting_tools(tmp_path: Path):
    source, _out, _tools, policy, job, pinned = _fixture(tmp_path)
    runner, reader, calls = _run_success(source)
    token = RenderCancellationToken()
    token.request_cancel()
    lifecycle = RenderJobLifecycle()

    with pytest.raises(RenderCancelledError):
        execute_render_job(
            job,
            policy,
            runner=runner,
            reader_factory=reader,
            pinned_loader=lambda _root: pinned,
            cancellation_token=token,
            lifecycle=lifecycle,
        )

    assert lifecycle.state is RenderJobState.CANCELLED
    assert calls == []
    assert not Path(job.output_path).exists()
