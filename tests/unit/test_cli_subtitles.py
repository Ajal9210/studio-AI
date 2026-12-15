from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from wedding_editor.cli import app

runner = CliRunner()


def _config(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    config = tmp_path / "studio.yaml"
    config.write_text(
        f"source_roots:\n  - {source.as_posix()}\n"
        f"output_root: {output.as_posix()}\n",
        encoding="utf-8",
    )
    return config, source, output


def test_subtitles_build_writes_srt_and_quality_report_without_changing_input(
    tmp_path: Path,
) -> None:
    config, source, output = _config(tmp_path)
    transcript = source / "transcript.json"
    transcript.write_text(
        json.dumps(
            {
                "schema": "studio-ai-transcript/1",
                "language": "uz",
                "segments": [
                    {
                        "start_ms": 0,
                        "end_ms": 1000,
                        "text": "Bu juda uzun subtitr satri, u o'qish uchun tez va uzun.",
                    },
                    {"start_ms": 900, "end_ms": 2500, "text": "Keyingi gap."},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    source_before = transcript.read_bytes()

    result = runner.invoke(
        app,
        ["subtitles", "build", "--transcript", str(transcript), "--config", str(config)],
    )

    assert result.exit_code == 0, result.output
    assert "Sifat hisoboti:" in result.output
    assert "Sifat ogohlantirishlari:" in result.output
    run_dirs = list(output.glob("subtitles-*"))
    assert len(run_dirs) == 1
    srt_path = run_dirs[0] / "subtitles.srt"
    report_path = run_dirs[0] / "subtitle_quality.json"
    assert srt_path.is_file()
    assert report_path.is_file()
    assert "Bu juda uzun subtitr" in srt_path.read_text(encoding="utf-8")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "studio-ai-subtitle-quality/1"
    codes = {issue["code"] for issue in report["issues"]}
    assert "reading_speed_high" in codes
    assert "cue_overlap" in codes
    assert transcript.read_bytes() == source_before


def test_subtitles_build_rejects_transcript_outside_approved_roots(
    tmp_path: Path,
) -> None:
    config, _, _ = _config(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text(
        json.dumps(
            {"segments": [{"start_ms": 0, "end_ms": 1000, "text": "Salom"}]}
        ),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["subtitles", "build", "--transcript", str(outside), "--config", str(config)],
    )

    assert result.exit_code == 2
    assert "tasdiqlangan" in result.output


def test_subtitles_build_rejects_invalid_transcript_without_output(
    tmp_path: Path,
) -> None:
    config, source, output = _config(tmp_path)
    transcript = source / "invalid.json"
    transcript.write_text(
        json.dumps({"segments": [{"start_ms": 100, "end_ms": 100, "text": "Xato"}]}),
        encoding="utf-8",
    )

    result = runner.invoke(
        app,
        ["subtitles", "build", "--transcript", str(transcript), "--config", str(config)],
    )

    assert result.exit_code == 1
    assert "validatsiyasi xatosi" in result.output
    assert list(output.iterdir()) == []
