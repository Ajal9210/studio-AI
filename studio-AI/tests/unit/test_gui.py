"""GUI loyiha amallari uchun displeysiz testlar."""

from __future__ import annotations

import json
import queue
from datetime import datetime
from pathlib import Path

import pytest

import wedding_editor.gui as gui
from wedding_editor.core.config import AppConfig
from wedding_editor.core.policy import ProtectionPolicy, build_policy
from wedding_editor.gui import (
    _resolve_indexed_source,
    create_project,
    render_single_clip_preview,
    summarize_media_index,
)


def _config(tmp_path: Path) -> tuple[AppConfig, Path]:
    source, output = tmp_path / "source", tmp_path / "output"
    source.mkdir()
    output.mkdir()
    original = source / "original.mp4"
    original.write_bytes(b"original-media-placeholder")
    return AppConfig(project_root=tmp_path, source_roots=(source,), output_root=output), original


def test_create_project_writes_only_metadata_to_output(tmp_path: Path) -> None:
    config, original = _config(tmp_path)
    before = original.read_bytes()
    folder, payload = create_project(
        config, "Samandar va Malika to'yi", now=datetime(2026, 11, 14, 10, 30)
    )
    assert folder.parent == config.output_root
    assert (folder / "project.json").is_file()
    assert payload["schema"] == "ai-editor-project/1"
    assert payload["title"] == "Samandar va Malika to'yi"
    assert original.read_bytes() == before
    assert [item.name for item in folder.iterdir()] == ["project.json"]


def test_create_project_never_overwrites_existing_project(tmp_path: Path) -> None:
    config, _ = _config(tmp_path)
    fixed = datetime(2026, 11, 14, 10, 30)
    first, _ = create_project(config, "Sinov", now=fixed)
    before = (first / "project.json").read_bytes()
    second, _ = create_project(config, "Sinov", now=fixed)
    assert second != first
    assert (first / "project.json").read_bytes() == before
    assert (second / "project.json").is_file()


@pytest.mark.parametrize("title", ["", "   ", "x" * 81])
def test_create_project_rejects_invalid_title(tmp_path: Path, title: str) -> None:
    config, _ = _config(tmp_path)
    with pytest.raises(ValueError):
        create_project(config, title)


def test_media_index_summary_reads_only_output_json_metadata(tmp_path: Path) -> None:
    config, original = _config(tmp_path)
    index_path = config.output_root / "media_index.json"
    index_path.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "files": [
                    {"extension": ".mp4", "duration_seconds": "60.5"},
                    {"extension": ".mp4", "duration_seconds": "39.5"},
                    {"extension": ".jpg"},
                    {"extension": ".png"},
                    {"extension": ".wav"},
                ],
            }
        ),
        encoding="utf-8",
    )
    before = original.read_bytes()
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)

    result = summarize_media_index(index_path, policy)

    assert result == {
        "videos": 2,
        "photos": 2,
        "audio": 1,
        "total": 5,
        "video_duration_seconds": 100.0,
    }
    assert original.read_bytes() == before


def test_media_index_summary_rejects_source_directory(tmp_path: Path) -> None:
    config, _ = _config(tmp_path)
    index_path = config.source_roots[0] / "media_index.json"
    index_path.write_text(
        json.dumps({"schema": "wedding-media-index/1", "files": []}),
        encoding="utf-8",
    )
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)

    with pytest.raises(ValueError, match="output"):
        summarize_media_index(index_path, policy)


def test_resolve_indexed_source_allows_only_indexed_source_file(tmp_path: Path) -> None:
    config, original = _config(tmp_path)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    payload = {"source_root": str(config.source_roots[0])}
    record = {
        "relative_path": "original.mp4",
        "extension": ".mp4",
        "size_bytes": original.stat().st_size,
    }

    assert _resolve_indexed_source(payload, record, policy) == original.resolve()


def test_resolve_indexed_source_rejects_path_traversal(tmp_path: Path) -> None:
    config, original = _config(tmp_path)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    payload = {"source_root": str(config.source_roots[0])}
    record = {
        "relative_path": "../output/forbidden.mp4",
        "extension": ".mp4",
        "size_bytes": original.stat().st_size,
    }

    with pytest.raises(ValueError, match="tashqariga"):
        _resolve_indexed_source(payload, record, policy)


def test_resolve_indexed_source_rejects_size_mismatch(tmp_path: Path) -> None:
    config, original = _config(tmp_path)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    payload = {"source_root": str(config.source_roots[0])}
    record = {
        "relative_path": "original.mp4",
        "extension": ".mp4",
        "size_bytes": original.stat().st_size + 1,
    }

    with pytest.raises(ValueError, match="hajmi"):
        _resolve_indexed_source(payload, record, policy)


def test_preview_worker_returns_success_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "preview.mp4"
    config, _ = _config(tmp_path)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    results: queue.Queue[tuple[bool, Path | Exception]] = queue.Queue()

    def fake_render(
        index_path: Path,
        media_id: str,
        config: AppConfig,
        policy: ProtectionPolicy,
    ) -> Path:
        assert index_path.name == "index.json"
        assert media_id == "clip-1"
        return output

    monkeypatch.setattr(gui, "render_single_clip_preview", fake_render)
    gui.WeddingEditorWindow._render_worker(
        tmp_path / "index.json",
        "clip-1",
        config,
        policy,
        results,
    )

    assert results.get_nowait() == (True, output)


def test_preview_worker_returns_error_without_touching_tk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config, _ = _config(tmp_path)
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)
    results: queue.Queue[tuple[bool, Path | Exception]] = queue.Queue()
    failure = RuntimeError("render failed")

    def fake_render(*_args: object) -> Path:
        raise failure

    monkeypatch.setattr(gui, "render_single_clip_preview", fake_render)
    gui.WeddingEditorWindow._render_worker(
        tmp_path / "index.json",
        "clip-1",
        config,
        policy,
        results,
    )

    succeeded, error = results.get_nowait()
    assert not succeeded
    assert error is failure


def test_render_preview_rejects_unknown_media_id_before_running_tools(tmp_path: Path) -> None:
    config, _ = _config(tmp_path)
    index_path = config.output_root / "media_index.json"
    index_path.write_text(
        json.dumps(
            {
                "schema": "wedding-media-index/1",
                "source_root": str(config.source_roots[0]),
                "files": [],
            }
        ),
        encoding="utf-8",
    )
    policy = build_policy(sources=config.source_roots, output_root=config.output_root)

    with pytest.raises(ValueError, match="topilmadi"):
        render_single_clip_preview(index_path, "missing-id", config, policy)
