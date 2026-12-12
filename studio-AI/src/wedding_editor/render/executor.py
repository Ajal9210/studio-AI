"""Safe execution of immutable V1 render jobs.

The executor only accepts MAIN_VIDEO hard-cut plans produced by the render
preflight. It uses pinned local tools, shell=False, read-only source hashing,
no-clobber output, FFprobe QC, and a receipt written only after all checks pass.
It deliberately does not clean up failed/partial output files.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from wedding_editor.core.paths import normalize_path
from wedding_editor.core.pinned_tools import PinnedTools, load_pinned_tools
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.core.runtime_guard import run_tool, run_tool_with_progress
from wedding_editor.core.safe_io import FileDigest, SafeWriter, sha256_file
from wedding_editor.core.source_reader import SourceReader
from wedding_editor.render.capabilities import (
    ExecutionRecommendation,
    MachineCapabilities,
    probe_machine,
    recommend_execution,
)
from wedding_editor.render.filtergraph import compile_main_video_filtergraph
from wedding_editor.render.plan import RenderJob
from wedding_editor.render.presets import (
    RenderProbe,
    build_encoder_args,
    get_render_preset,
    parse_ffprobe_payload,
    validate_render_probe,
)
from wedding_editor.render.progress import (
    RenderCancellationToken,
    RenderCancelledError,
    RenderJobLifecycle,
    RenderJobState,
    RenderProgress,
)

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

ToolRunner = Callable[..., subprocess.CompletedProcess[str]]
ProgressCallback = Callable[[RenderProgress], None]
ReaderFactory = Callable[[ProtectionPolicy], SourceReader]
PinnedLoader = Callable[[Path], PinnedTools]


class RenderExecutionResult(BaseModel):
    """Successful render result; no instance is returned before receipt commit."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    job_id: str
    output_path: Path
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_size_bytes: int = Field(gt=0)
    frame_count: int = Field(gt=0)
    duration_seconds: float = Field(gt=0)
    preset_id: str
    ffmpeg_version: str
    receipt_path: Path


def _source_entries(job: RenderJob) -> tuple[tuple[str, str], ...]:
    entries = [(item.source_path, item.source_sha256) for item in job.plan.inputs]
    entries.extend((item.source_path, item.sha256) for item in job.plan.audio_assets)
    return tuple(entries)


def _source_snapshots(
    job: RenderJob,
    policy: ProtectionPolicy,
    reader: SourceReader,
) -> dict[str, FileDigest]:
    snapshots: dict[str, FileDigest] = {}
    for source_value, expected_sha256 in _source_entries(job):
        source = normalize_path(source_value)
        if policy.role_of(source) is not PathRole.SOURCE:
            raise PermissionError(f"Render input is not an approved source: {source}")
        key = str(source).casefold()
        if key in snapshots:
            if snapshots[key].sha256 != expected_sha256:
                raise RuntimeError(f"Conflicting source hashes in render plan: {source}")
            continue
        digest = reader.check(source)
        if digest.sha256 != expected_sha256:
            raise RuntimeError(f"Source SHA-256 does not match render plan: {source}")
        snapshots[key] = digest
    return snapshots


def _assert_sources_unchanged(
    expected: dict[str, FileDigest],
    job: RenderJob,
    reader: SourceReader,
) -> None:
    entries = {
        str(normalize_path(path)).casefold(): (normalize_path(path), digest)
        for path, digest in _source_entries(job)
    }
    for key, before in expected.items():
        source_path, planned_hash = entries[key]
        after = reader.check(source_path)
        if after.sha256 != before.sha256 or after.sha256 != planned_hash:
            raise RuntimeError(f"Source integrity changed during render: {before.path}")


def _execute_render_job_impl(
    job: RenderJob,
    policy: ProtectionPolicy,
    *,
    runner: ToolRunner = run_tool,
    reader_factory: ReaderFactory = SourceReader,
    pinned_loader: PinnedLoader = load_pinned_tools,
    timeout_seconds: float = 3600.0,
    cancellation_token: RenderCancellationToken,
    progress_callback: ProgressCallback | None,
    lifecycle: RenderJobLifecycle,
    capabilities: MachineCapabilities | None = None,
) -> RenderExecutionResult:
    """Execute and QC a V1 job. Tests should inject synthetic runners/readers.

    Source media is only read for SHA-256 checks and passed as FFmpeg inputs.
    No source path is ever used as an output. A failed render leaves any partial
    output untouched for explicit inspection; no delete/rename operation exists.
    """
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be finite and positive")
    if not _JOB_ID_RE.fullmatch(job.job_id):
        raise ValueError("job_id must contain only letters, digits, underscore, or hyphen")
    token = cancellation_token
    token.raise_if_cancelled()
    lifecycle.transition(RenderJobState.PREFLIGHT)

    preset = get_render_preset(job.plan.preset_id)
    if job.plan.target.profile_id != job.plan.profile_id:
        raise ValueError("Render target profile does not match the immutable plan")
    if (job.plan.target.fps_num, job.plan.target.fps_den) != (
        job.plan.sequence_fps_num,
        job.plan.sequence_fps_den,
    ):
        raise ValueError("Render target FPS does not match the sequence timebase")
    output = normalize_path(job.output_path)
    policy.assert_writable(output)
    if not output.is_relative_to(policy.output_root):
        raise PermissionError("Render output must be inside the configured output root")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Render output already exists; no-clobber policy: {output}")
    if output in {normalize_path(path) for path, _digest in _source_entries(job)}:
        raise PermissionError("Render output cannot be a source media path")
    if output.suffix.casefold() != f".{preset.container}":
        raise ValueError("Output extension does not match the selected render preset")

    relative_output = output.relative_to(policy.output_root)
    receipt_relative = Path("render-receipts") / f"{job.job_id}.json"
    writer = SafeWriter(policy.output_root)
    receipt_path = writer.path(receipt_relative)
    if receipt_path.exists() or receipt_path.is_symlink():
        raise FileExistsError(f"Render receipt already exists; no-clobber policy: {receipt_path}")
    if relative_output.parent != Path("."):
        writer.ensure_dir(relative_output.parent)
    if writer.path(relative_output) != output:
        raise PermissionError("SafeWriter output path identity mismatch")
    policy.assert_writable(output)

    if policy.tools_dir is None:
        raise PermissionError("Pinned tools directory is required for rendering")
    tools_dir = policy.tools_dir
    pinned = pinned_loader(tools_dir)
    if normalize_path(tools_dir) != pinned.root:
        raise PermissionError("Loaded pinned tools root does not match ProtectionPolicy")
    ffmpeg = pinned.binary("ffmpeg.exe").path
    ffprobe = pinned.binary("ffprobe.exe").path

    reader = reader_factory(policy)
    before = _source_snapshots(job, policy, reader)
    graph = compile_main_video_filtergraph(job.plan, preset)

    token.raise_if_cancelled()
    lifecycle.transition(RenderJobState.RENDERING)
    ffmpeg_args = ["-hide_banner", "-loglevel", "warning", "-nostats", "-progress", "pipe:1", "-n"]
    for source_path, _digest in _source_entries(job):
        ffmpeg_args.extend(["-i", str(normalize_path(source_path))])
    ffmpeg_args.extend(
        [
            "-filter_complex",
            graph.filter_complex,
            "-map",
            f"[{graph.output_label}]",
            "-frames:v",
            str(graph.expected_frames),
            *build_encoder_args(preset),
            *(["-map", f"[{graph.audio_output_label}]"] if graph.audio_output_label else ["-an"]),
            "-sn",
            "-dn",
            "-metadata",
            "title=KARIMOV PRODUCTION AI Editor",
            str(output),
        ]
    )
    ffmpeg_inputs = [normalize_path(path) for path, _digest in _source_entries(job)]
    duration_us = int(
        Fraction(
            job.plan.total_frames * job.plan.sequence_fps_den * 1_000_000,
            job.plan.sequence_fps_num,
        )
    )
    if runner is run_tool:
        rendered = run_tool_with_progress(
            ffmpeg,
            ffmpeg_args,
            tools_dir=tools_dir,
            policy=policy,
            input_paths=ffmpeg_inputs,
            output_path=output,
            pinned=pinned,
            timeout=timeout_seconds,
            cancellation_token=token,
            progress_callback=progress_callback,
            total_frames=job.plan.total_frames,
            duration_us=duration_us,
        )
    else:
        # Injected test runners stay deterministic and never launch a child process.
        token.raise_if_cancelled()
        rendered = runner(
            ffmpeg,
            ffmpeg_args,
            tools_dir=tools_dir,
            policy=policy,
            input_paths=ffmpeg_inputs,
            output_path=output,
            pinned=pinned,
            timeout=timeout_seconds,
        )
        token.raise_if_cancelled()
    if rendered.returncode != 0:
        raise RuntimeError(f"FFmpeg render failed: {rendered.stderr[-3000:]}")
    if not output.is_file() or output.is_symlink() or output.stat().st_size <= 0:
        raise RuntimeError("FFmpeg did not produce a valid regular output file")
    lifecycle.transition(RenderJobState.VERIFYING)

    _assert_sources_unchanged(before, job, reader)
    token.raise_if_cancelled()

    probe_args = [
        "-v",
        "error",
        "-count_frames",
        "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height,avg_frame_rate,"
        "nb_read_frames,pix_fmt,color_primaries,color_transfer,color_space,color_range,"
        "sample_rate,channels",
        "-of",
        "json",
        str(output),
    ]
    probed = runner(
        ffprobe,
        probe_args,
        tools_dir=tools_dir,
        policy=policy,
        input_paths=[output],
        pinned=pinned,
        timeout=60.0,
    )
    token.raise_if_cancelled()
    if probed.returncode != 0:
        raise RuntimeError(f"FFprobe render validation failed: {probed.stderr[-3000:]}")
    try:
        payload = json.loads(probed.stdout)
        probe: RenderProbe = parse_ffprobe_payload(payload, container=preset.container)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise RuntimeError(f"Rendered output metadata is invalid: {exc}") from exc
    if probe.audio_codec is not None and graph.audio_output_label is None:
        raise RuntimeError(
            "Renderer must not produce an audio stream without planned audio inputs"
        )

    expected_duration = float(
        Fraction(job.plan.total_frames * job.plan.sequence_fps_den, job.plan.sequence_fps_num)
    )
    qc = validate_render_probe(
        probe,
        preset,
        job.plan.target,
        expected_duration_seconds=expected_duration,
        audio_required=graph.audio_output_label is not None,
        duration_tolerance_seconds=max(0.05, job.plan.sequence_fps_den / job.plan.sequence_fps_num),
    )
    if not qc.passed:
        raise RuntimeError("Rendered output failed technical QC: " + ", ".join(qc.issues))

    _assert_sources_unchanged(before, job, reader)
    token.raise_if_cancelled()
    output_digest = sha256_file(output)
    output_size = output.stat().st_size
    receipt = {
        "schema": "karimov-render-receipt/1",
        "job_id": job.job_id,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "preset_id": preset.preset_id,
        "profile_id": job.plan.profile_id,
        "output_path": str(output),
        "output_sha256": output_digest,
        "output_size_bytes": output_size,
        "frame_count": probe.frame_count,
        "audio_included": graph.audio_output_label is not None,
        "duration_seconds": probe.duration_seconds,
        "ffmpeg_version": pinned.version,
        "source_files": [
            {
                "path": digest.path,
                "sha256": digest.sha256,
                "size_bytes": digest.size,
            }
            for digest in before.values()
        ],
        "qc": {"passed": True, "issues": []},
    }
    if capabilities is not None:
        recommendation = recommend_execution(job.plan.profile_id, capabilities)
        receipt["capabilities_advice"] = recommendation.model_dump(mode="json")
    token.raise_if_cancelled()
    writer.write_json(receipt_relative, receipt, overwrite=False)
    return RenderExecutionResult(
        job_id=job.job_id,
        output_path=output,
        output_sha256=output_digest,
        output_size_bytes=output_size,
        frame_count=probe.frame_count,
        duration_seconds=probe.duration_seconds,
        preset_id=preset.preset_id,
        ffmpeg_version=pinned.version,
        receipt_path=receipt_path,
    )


def preflight_render_capabilities(
    job: RenderJob,
    *,
    output_root: Path | None = None,
    ffmpeg_path: Path | None = None,
    capabilities: MachineCapabilities | None = None,
) -> ExecutionRecommendation:
    """Assess local machine capabilities for a validated RenderJob without touching media."""
    resolved_caps = capabilities or probe_machine(
        output_root=output_root or Path(job.output_path).parent,
        ffmpeg_path=ffmpeg_path,
    )
    return recommend_execution(job.plan.profile_id, resolved_caps)


__all__ = [
    "RenderExecutionResult",
    "execute_render_job",
    "preflight_render_capabilities",
]


def execute_render_job(
    job: RenderJob,
    policy: ProtectionPolicy,
    *,
    runner: ToolRunner = run_tool,
    reader_factory: ReaderFactory = SourceReader,
    pinned_loader: PinnedLoader = load_pinned_tools,
    timeout_seconds: float = 3600.0,
    cancellation_token: RenderCancellationToken | None = None,
    progress_callback: ProgressCallback | None = None,
    lifecycle: RenderJobLifecycle | None = None,
    capabilities: MachineCapabilities | None = None,
) -> RenderExecutionResult:
    """Execute one guarded render and expose lifecycle/progress callbacks.

    The default FFmpeg path owns its Popen child and can cooperatively cancel
    only that child. Injected runners remain test-only and are never terminated.
    """
    token = cancellation_token or RenderCancellationToken()
    state = lifecycle or RenderJobLifecycle()
    try:
        result = _execute_render_job_impl(
            job,
            policy,
            runner=runner,
            reader_factory=reader_factory,
            pinned_loader=pinned_loader,
            timeout_seconds=timeout_seconds,
            cancellation_token=token,
            progress_callback=progress_callback,
            lifecycle=state,
            capabilities=capabilities,
        )
    except RenderCancelledError:
        if not state.is_terminal:
            state.transition(RenderJobState.CANCELLED)
        raise
    except BaseException:
        if not state.is_terminal:
            state.transition(RenderJobState.FAILED)
        raise

    state.transition(RenderJobState.COMPLETED)
    if progress_callback is not None:
        duration_us = int(
            Fraction(
                job.plan.total_frames * job.plan.sequence_fps_den * 1_000_000,
                job.plan.sequence_fps_num,
            )
        )
        with suppress(Exception):
            progress_callback(
                RenderProgress(
                    frame=job.plan.total_frames,
                    fps=None,
                    out_time_us=duration_us,
                    speed=None,
                    percent=100.0,
                    ended=True,
                )
            )
    return result
