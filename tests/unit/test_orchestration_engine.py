"""Synthetic tests for the AI Core execution engine."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter
from wedding_editor.orchestration.contracts import (
    JobRequest,
    JobState,
    ModuleSpec,
    StageResult,
    StageStatus,
)
from wedding_editor.orchestration.engine import JobExecutionError, run_job
from wedding_editor.orchestration.registry import ModuleRegistry


_DIGEST = "a" * 64


def _setup_roots(tmp_path: Path) -> tuple[Path, Path, ProtectionPolicy, SafeWriter]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = ProtectionPolicy(sources=(source,), output_root=output)
    writer = SafeWriter(output)
    return source, output, policy, writer


def _result(module_id: str, status: StageStatus = StageStatus.COMPLETED) -> StageResult:
    return StageResult(
        module_id=module_id,
        status=status,
        implementation_version="test",
    )


def _registry(
    modules: tuple[tuple[str, tuple[str, ...], bool, Callable[[Any], StageResult]], ...],
) -> ModuleRegistry:
    registry = ModuleRegistry()
    for module_id, dependencies, required, executor in modules:
        registry.register(
            ModuleSpec(
                module_id=module_id,
                implementation_version="test",
                dependencies=dependencies,
                required=required,
            ),
            executor,
        )
    return registry


def test_run_job_executes_dependencies_and_stops_for_human_review(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    seen: list[str] = []
    registry = _registry(
        (
            (
                "media_inventory",
                (),
                True,
                lambda _ctx: seen.append("inventory") or _result("media_inventory"),
            ),
            (
                "scene_detection",
                ("media_inventory",),
                True,
                lambda _ctx: seen.append("scenes") or _result("scene_detection"),
            ),
            (
                "quality_scoring",
                ("scene_detection",),
                True,
                lambda _ctx: seen.append("quality") or _result("quality_scoring"),
            ),
        )
    )
    checkpoints = []
    progress = []
    request = JobRequest(
        source_root=source,
        output_root=output,
        profile_id="wedding_cinematic",
        options={"limit": 2},
    )

    result = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("quality_scoring",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=checkpoints.append,
        progress_callback=lambda *args: progress.append(args),
    )

    assert seen == ["inventory", "scenes", "quality"]
    assert result.state is JobState.READY_FOR_REVIEW
    assert result.checkpoint.options == {"limit": 2}
    assert result.checkpoint.completed_stage_ids == (
        "media_inventory",
        "scene_detection",
        "quality_scoring",
    )
    assert len(checkpoints) == 4
    assert len(progress) == 3


def test_optional_module_failure_is_warning_and_pipeline_continues(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    registry = _registry(
        (
            ("media_inventory", (), True, lambda _ctx: _result("media_inventory")),
            (
                "scene_detection",
                ("media_inventory",),
                False,
                lambda _ctx: (_ for _ in ()).throw(RuntimeError("optional unavailable")),
            ),
            (
                "quality_scoring",
                ("scene_detection",),
                True,
                lambda _ctx: _result("quality_scoring"),
            ),
        )
    )
    request = JobRequest(source_root=source, output_root=output, profile_id="wedding_cinematic")

    result = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("quality_scoring",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
    )

    assert result.state is JobState.READY_FOR_REVIEW
    assert result.stage_results[1].status is StageStatus.WARNING
    assert "scene_detection" in result.checkpoint.completed_stage_ids
    assert "optional unavailable" in result.stage_results[1].warnings[0]


def test_required_module_failure_stops_pipeline(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    called: list[str] = []
    registry = _registry(
        (
            ("media_inventory", (), True, lambda _ctx: _result("media_inventory")),
            (
                "scene_detection",
                ("media_inventory",),
                True,
                lambda _ctx: (_ for _ in ()).throw(RuntimeError("broken detector")),
            ),
            (
                "quality_scoring",
                ("scene_detection",),
                True,
                lambda _ctx: called.append("quality") or _result("quality_scoring"),
            ),
        )
    )
    request = JobRequest(source_root=source, output_root=output, profile_id="wedding_cinematic")

    result = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("quality_scoring",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
    )

    assert result.state is JobState.FAILED
    assert called == []
    assert result.stage_results[-1].status is StageStatus.FAILED


def test_job_rejects_output_root_mismatch_and_bad_manifest_digest(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    registry = _registry((("media_inventory", (), True, lambda _ctx: _result("media_inventory")),))
    request = JobRequest(source_root=source, output_root=output, profile_id="wedding_cinematic")

    with pytest.raises(JobExecutionError, match="SHA-256"):
        run_job(
            request,
            policy=policy,
            writer=writer,
            registry=registry,
            selected_module_ids=("media_inventory",),
            source_manifest_digest="invalid",
            checkpoint_callback=lambda _checkpoint: None,
        )

    other_writer = SafeWriter(tmp_path / "elsewhere")
    with pytest.raises(JobExecutionError, match="SafeWriter root"):
        run_job(
            request,
            policy=policy,
            writer=other_writer,
            registry=registry,
            selected_module_ids=("media_inventory",),
            source_manifest_digest=_DIGEST,
            checkpoint_callback=lambda _checkpoint: None,
        )


def test_cancellation_is_recorded_as_terminal_state(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    registry = _registry((("media_inventory", (), True, lambda _ctx: _result("media_inventory")),))
    request = JobRequest(source_root=source, output_root=output, profile_id="wedding_cinematic")

    result = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("media_inventory",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
        cancellation_requested=lambda: True,
    )

    assert result.state is JobState.CANCELLED
    assert result.stage_results == ()



def test_resume_from_checkpoint_skips_completed_stages(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    seen: list[str] = []
    registry = _registry(
        (
            (
                "media_inventory",
                (),
                True,
                lambda _ctx: seen.append("inventory") or _result("media_inventory"),
            ),
            (
                "scene_detection",
                ("media_inventory",),
                True,
                lambda _ctx: seen.append("scenes") or _result("scene_detection"),
            ),
        )
    )
    request = JobRequest(
        source_root=source,
        output_root=output,
        profile_id="wedding_cinematic",
    )
    cancellation_checks = 0

    def cancel_after_first_stage() -> bool:
        nonlocal cancellation_checks
        cancellation_checks += 1
        return cancellation_checks > 1

    interrupted = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("scene_detection",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
        cancellation_requested=cancel_after_first_stage,
    )

    assert interrupted.state is JobState.CANCELLED
    assert interrupted.checkpoint.completed_stage_ids == ("media_inventory",)
    assert seen == ["inventory"]

    resumed = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("scene_detection",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
        resume_from=interrupted.checkpoint,
    )

    assert resumed.state is JobState.READY_FOR_REVIEW
    assert resumed.checkpoint.completed_stage_ids == ("media_inventory", "scene_detection")
    assert seen == ["inventory", "scenes"]


def test_resume_rejects_changed_source_manifest(tmp_path: Path) -> None:
    source, output, policy, writer = _setup_roots(tmp_path)
    registry = _registry(
        (("media_inventory", (), True, lambda _ctx: _result("media_inventory")),)
    )
    request = JobRequest(
        source_root=source,
        output_root=output,
        profile_id="wedding_cinematic",
    )
    interrupted = run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=("media_inventory",),
        source_manifest_digest=_DIGEST,
        checkpoint_callback=lambda _checkpoint: None,
        cancellation_requested=lambda: True,
    )

    with pytest.raises(JobExecutionError, match="manifest digest"):
        run_job(
            request,
            policy=policy,
            writer=writer,
            registry=registry,
            selected_module_ids=("media_inventory",),
            source_manifest_digest="b" * 64,
            checkpoint_callback=lambda _checkpoint: None,
            resume_from=interrupted.checkpoint,
        )
