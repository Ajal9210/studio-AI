"""Read-only Ingest index tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from wedding_editor.cli import app
from wedding_editor.core.errors import AccessDeniedError, MediaError
from wedding_editor.core.ingest import build_media_index, write_media_index
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import SafeWriter

runner = CliRunner()


def _fixture(tmp_path: Path, files: list[tuple[str, bytes]] | None = None):
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    for relative, data in files or [("clip.mp4", b"VIDEO")]:
        target = source / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    policy = build_policy(sources=(source,), output_root=output)
    entries = []
    for relative, _ in files or [("clip.mp4", b"VIDEO")]:
        target = source / relative
        entries.append(
            {
                "source_relative_path": relative.replace("/", "\\"),
                "format": {
                    "filename": str(target),
                    "size": str(target.stat().st_size),
                    "duration": "12.5",
                    "format_name": "mov,mp4,m4a,3gp,3g2,mj2",
                    "bit_rate": "1000",
                },
                "streams": [
                    {
                        "index": 0,
                        "codec_type": "video",
                        "codec_name": "h264",
                        "width": 1920,
                        "height": 1080,
                        "avg_frame_rate": "25/1",
                    }
                ],
            }
        )
    report = {
        "report_type": "READ_ONLY_MEDIA_TECHNICAL_INVENTORY",
        "created_local": "2026-11-14T00:00:00+05:00",
        "source_root": str(source),
        "files_found": len(entries),
        "files": entries,
    }
    inventory = output / "inventory.json"
    inventory.write_text(json.dumps(report), encoding="utf-8")
    return source, output, policy, inventory, report


def test_build_index_is_sorted_and_metadata_only(tmp_path: Path) -> None:
    _, _, policy, inventory, _ = _fixture(
        tmp_path, [("z/last.mp4", b"Z"), ("a/first.mp4", b"A")]
    )

    result = build_media_index(inventory, policy)

    assert result["files_indexed"] == 2
    assert [item["relative_path"] for item in result["files"]] == [
        "a/first.mp4",
        "z/last.mp4",
    ]
    assert result["content_hashes_generated"] is False
    assert all(item["sha256"] is None for item in result["files"])
    assert result["files"][0]["streams"][0]["codec_name"] == "h264"


def test_write_index_uses_safe_writer_and_new_file(tmp_path: Path) -> None:
    _, output, policy, inventory, _ = _fixture(tmp_path)
    run = output / "ingest-test"
    writer = SafeWriter(run)
    writer.ensure_root(fresh=True)

    result = write_media_index(inventory, policy, writer)

    index_path = run / "media_index.json"
    assert index_path.is_file()
    assert json.loads(index_path.read_text(encoding="utf-8"))["files_indexed"] == 1
    assert result["files_indexed"] == 1


@pytest.mark.parametrize(
    "bad_path", ["../outside.mp4", "..\\\\outside.mp4", "C:\\outside.mp4", "\\root.mp4"]
)
def test_unsafe_relative_path_is_rejected(tmp_path: Path, bad_path: str) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["files"][0]["source_relative_path"] = bad_path
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(AccessDeniedError):
        build_media_index(inventory, policy)


def test_stale_report_size_is_rejected(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["files"][0]["format"]["size"] = "999"
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(MediaError, match="eskirgan"):
        build_media_index(inventory, policy)


def test_inventory_source_must_match_policy(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["source_root"] = str(tmp_path / "other")
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(AccessDeniedError):
        build_media_index(inventory, policy)


def test_duplicate_casefolded_paths_are_rejected(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    duplicate = dict(report["files"][0])
    duplicate["source_relative_path"] = "CLIP.MP4"
    report["files"].append(duplicate)
    report["files_found"] = 2
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(MediaError, match="Takroriy"):
        build_media_index(inventory, policy)


def test_unsupported_extension_is_reported_not_indexed(tmp_path: Path) -> None:
    source, _, policy, inventory, report = _fixture(tmp_path)
    extra = source / "notes.txt"
    extra.write_text("not media", encoding="utf-8")
    report["files"].append(
        {
            "source_relative_path": "notes.txt",
            "format": {"size": str(extra.stat().st_size)},
            "streams": [],
        }
    )
    report["files_found"] = 2
    inventory.write_text(json.dumps(report), encoding="utf-8")

    result = build_media_index(inventory, policy)

    assert result["files_indexed"] == 1
    assert result["unsupported_files"] == ["notes.txt"]


def test_files_found_mismatch_is_rejected(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["files_found"] = 4
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(MediaError, match="files_found"):
        build_media_index(inventory, policy)


def test_wrong_report_type_is_rejected(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["report_type"] = "OTHER"
    inventory.write_text(json.dumps(report), encoding="utf-8")

    with pytest.raises(MediaError, match="Noto'g'ri inventar turi"):
        build_media_index(inventory, policy)


def test_cli_builds_index_in_new_output_directory(tmp_path: Path) -> None:
    _, output, _, inventory, _ = _fixture(tmp_path)
    source = tmp_path / "source"
    config = tmp_path / "config.yaml"
    config.write_text(
        f"source_roots:{chr(10)}  - '{source.as_posix()}'{chr(10)}"
        f"output_root: '{output.as_posix()}'{chr(10)}",
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["ingest", "build", "--inventory", str(inventory), "--config", str(config)],
    )

    assert result.exit_code == 0, result.output
    index_files = list(output.glob("ingest-*/media_index.json"))
    assert len(index_files) == 1
    assert json.loads(index_files[0].read_text(encoding="utf-8"))["files_indexed"] == 1

def test_build_index_preserves_audio_stream_timing_metadata(tmp_path: Path) -> None:
    _, _, policy, inventory, report = _fixture(tmp_path)
    report["files"][0]["streams"].append(
        {
            "index": 1,
            "codec_type": "audio",
            "codec_name": "aac",
            "sample_rate": "48000",
            "channels": 2,
            "duration_ts": "600000",
            "time_base": "1/48000",
            "start_pts": "0",
            "start_time": "0.000000",
        }
    )
    inventory.write_text(json.dumps(report), encoding="utf-8")

    result = build_media_index(inventory, policy)

    audio = result["files"][0]["streams"][1]
    assert audio["sample_rate"] == "48000"
    assert audio["duration_ts"] == "600000"
    assert audio["time_base"] == "1/48000"
    assert audio["start_pts"] == "0"
