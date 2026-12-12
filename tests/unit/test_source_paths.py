from __future__ import annotations

from pathlib import Path

import pytest

from wedding_editor.analysis.source_paths import resolve_index_record_path
from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import build_policy


def test_resolve_multi_root_absolute_source_path(tmp_path: Path) -> None:
    first_root = tmp_path / "camera-a"
    second_root = tmp_path / "camera-b"
    output = tmp_path / "output"
    first_root.mkdir()
    second_root.mkdir()
    output.mkdir()
    clip = second_root / "take-01.mp4"
    clip.write_bytes(b"camera-b-media")
    policy = build_policy(
        sources=(first_root, second_root),
        output_root=output,
    )

    resolved = resolve_index_record_path(
        {
            "source_path": str(clip),
            "relative_path": "root-002/camera-b/take-01.mp4",
            "size_bytes": clip.stat().st_size,
        },
        source_root=first_root,
        policy=policy,
    )

    assert resolved == clip.resolve()


def test_resolve_multi_root_rejects_unapproved_path(tmp_path: Path) -> None:
    approved = tmp_path / "approved"
    outside = tmp_path / "outside"
    output = tmp_path / "output"
    approved.mkdir()
    outside.mkdir()
    output.mkdir()
    clip = outside / "secret.mp4"
    clip.write_bytes(b"not-approved")
    policy = build_policy(sources=(approved,), output_root=output)

    with pytest.raises(MediaError, match="outside approved"):
        resolve_index_record_path(
            {"source_path": str(clip), "size_bytes": clip.stat().st_size},
            source_root=approved,
            policy=policy,
        )


def test_resolve_multi_root_detects_changed_file_size(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "clip.mp4"
    clip.write_bytes(b"changed")
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(MediaError, match="changed size"):
        resolve_index_record_path(
            {"source_path": str(clip), "size_bytes": 2},
            source_root=source,
            policy=policy,
        )


def test_legacy_relative_index_records_remain_supported(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    clip = source / "legacy.mp4"
    clip.write_bytes(b"legacy")
    policy = build_policy(sources=(source,), output_root=output)

    resolved = resolve_index_record_path(
        {"relative_path": "legacy.mp4", "size_bytes": clip.stat().st_size},
        source_root=source,
        policy=policy,
    )

    assert resolved == clip.resolve()


def test_legacy_relative_index_rejects_parent_traversal(tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    policy = build_policy(sources=(source,), output_root=output)

    with pytest.raises(MediaError, match="escapes"):
        resolve_index_record_path(
            {"relative_path": "../outside.mp4", "size_bytes": 1},
            source_root=source,
            policy=policy,
        )
