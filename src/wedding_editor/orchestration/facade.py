"""Public AI Core entry point for the existing protected local media pipeline."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import ProtectionPolicy
from wedding_editor.core.safe_io import SafeWriter

from .adapters import create_default_registry, restore_default_artifacts
from .contracts import JobCheckpoint, JobRequest
from .engine import (
    CheckpointCallback,
    JobExecutionResult,
    ProgressCallback,
    run_job,
)


def run_profile_job(
    request: JobRequest,
    *,
    config: AppConfig,
    index_path: Path,
    policy: ProtectionPolicy,
    writer: SafeWriter,
    checkpoint_callback: CheckpointCallback,
    progress_callback: ProgressCallback | None = None,
    cancellation_requested: Any | None = None,
    resume_from: JobCheckpoint | None = None,
) -> JobExecutionResult:
    """Run the implemented profile pipeline through AI Core.

    The media-index bytes are hashed as the immutable input-manifest identity.
    No source media or Premiere project is modified. The result stops at
    READY_FOR_REVIEW; Premiere application and rendering remain separate,
    explicitly approved actions.
    """
    index_file = index_path.resolve(strict=True)
    digest = hashlib.sha256(index_file.read_bytes()).hexdigest()
    registry = create_default_registry(config=config, index_path=index_file)
    initial_artifacts = (
        restore_default_artifacts(
            request=request,
            checkpoint=resume_from,
            index_path=index_file,
            policy=policy,
            writer=writer,
        )
        if resume_from is not None
        else None
    )
    selected = (
        "media_inventory",
        "scene_detection",
        "quality_scoring",
        "camera_sync",
        "creative_director",
        "editing_engine",
        "audio_engine",
        "quality_inspector",
    )
    return run_job(
        request,
        policy=policy,
        writer=writer,
        registry=registry,
        selected_module_ids=selected,
        source_manifest_digest=digest,
        checkpoint_callback=checkpoint_callback,
        progress_callback=progress_callback,
        cancellation_requested=cancellation_requested,
        resume_from=resume_from,
        initial_artifacts=initial_artifacts,
    )
