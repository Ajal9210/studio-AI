"""``cli`` uchun testlar — buyruqlar va exit code'lar."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from typer.testing import CliRunner

from wedding_editor import cli as cli_mod
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.cli import app
from wedding_editor.core.audit import AUDIT_RELATIVE
from wedding_editor.core.manifest import latest_run_dir
from wedding_editor.core.models import EDL, Shot
from wedding_editor.doctor import Check

runner = CliRunner()


def test_version_command() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "AI Editor" in result.output


def test_config_command_prints_json() -> None:
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0
    assert "1920" in result.output
    assert "export" in result.output


def test_config_command_rejects_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("nomalum: 1\n", encoding="utf-8")
    result = runner.invoke(app, ["config", "--path", str(path)])
    assert result.exit_code == 2


def test_doctor_exits_zero_when_all_ok(monkeypatch) -> None:
    monkeypatch.setattr(cli_mod, "run_doctor", lambda cfg: [Check("Python", "ok", "3.12.16")])
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0
    assert "Python" in result.output


def test_doctor_exits_one_on_failure(monkeypatch) -> None:
    monkeypatch.setattr(
        cli_mod, "run_doctor", lambda cfg: [Check("FFmpeg", "fail", "topilmadi", "qo'ying")]
    )
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 1


def test_doctor_warns_but_succeeds(monkeypatch) -> None:
    monkeypatch.setattr(
        cli_mod, "run_doctor", lambda cfg: [Check("Premiere Pro", "warn", "topilmadi")]
    )
    result = runner.invoke(app, ["doctor"])
    assert result.exit_code == 0


def test_doctor_rejects_broken_config(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("nomalum: 1\n", encoding="utf-8")
    result = runner.invoke(app, ["doctor", "--config", str(path)])
    assert result.exit_code == 2


def _protection_config(tmp_path: Path) -> tuple[Path, Path, Path]:
    src = tmp_path / "manba"
    out = tmp_path / "output"
    src.mkdir()
    out.mkdir()
    (src / "a.txt").write_bytes(b"AAA")
    config = tmp_path / "himoya.yaml"
    config.write_text(
        f"source_roots:\n  - {src.as_posix()}\noutput_root: {out.as_posix()}\n",
        encoding="utf-8",
    )
    return config, src, out


class TestProtectCommands:
    def test_status_prints_policy(self, tmp_path: Path) -> None:
        config, src, _ = _protection_config(tmp_path)

        result = runner.invoke(app, ["protect", "status", "--config", str(config)])

        assert result.exit_code == 0
        assert "id=" in result.output
        assert "manba" in result.output
        assert str(src) in result.output

    def test_status_without_output_exits_two(self) -> None:
        result = runner.invoke(app, ["protect", "status"])
        assert result.exit_code == 2

    def test_manifest_creates_run_directory(self, tmp_path: Path) -> None:
        config, _, out = _protection_config(tmp_path)

        result = runner.invoke(app, ["protect", "manifest", "--config", str(config)])

        assert result.exit_code == 0
        run = latest_run_dir(out)
        assert run is not None
        assert (run / "manifest.begin.json").is_file()

    def test_verify_clean_run_succeeds(self, tmp_path: Path) -> None:
        config, _, _ = _protection_config(tmp_path)
        runner.invoke(app, ["protect", "manifest", "--config", str(config)])

        result = runner.invoke(app, ["protect", "verify", "--config", str(config)])

        assert result.exit_code == 0
        assert "o'zgarmagan" in result.output

    def test_verify_detects_change(self, tmp_path: Path) -> None:
        config, src, _ = _protection_config(tmp_path)
        runner.invoke(app, ["protect", "manifest", "--config", str(config)])
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'ZZZ')",
                str(src / "a.txt"),
            ],
            check=True,
        )

        result = runner.invoke(app, ["protect", "verify", "--config", str(config)])

        assert result.exit_code == 1
        assert "o'zgargan" in result.output

    def test_verify_without_run_exits_two(self, tmp_path: Path) -> None:
        config, _, _ = _protection_config(tmp_path)

        result = runner.invoke(app, ["protect", "verify", "--config", str(config)])

        assert result.exit_code == 2

    def test_audit_verify_without_run_exits_two(self, tmp_path: Path) -> None:
        config, _, _ = _protection_config(tmp_path)

        result = runner.invoke(app, ["protect", "audit-verify", "--config", str(config)])

        assert result.exit_code == 2

    def test_audit_verify_clean_run_succeeds(self, tmp_path: Path) -> None:
        config, _, _ = _protection_config(tmp_path)
        runner.invoke(app, ["protect", "manifest", "--config", str(config)])

        result = runner.invoke(app, ["protect", "audit-verify", "--config", str(config)])

        assert result.exit_code == 0
        assert "buzilmagan" in result.output

    def test_audit_verify_detects_tamper(self, tmp_path: Path) -> None:
        config, _, out = _protection_config(tmp_path)
        runner.invoke(app, ["protect", "manifest", "--config", str(config)])
        run = latest_run_dir(out)
        assert run is not None
        path = run / AUDIT_RELATIVE
        data = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        data["op"] = "source.delete"
        path.write_text(json.dumps(data) + "\n", encoding="utf-8")

        result = runner.invoke(app, ["protect", "audit-verify", "--config", str(config)])

        assert result.exit_code == 1
        assert "buzilgan" in result.output


def _write_shots_aggregate(path: Path) -> None:
    document = ShotsDocument(
        media_id="camera-a",
        relative_path="camera-a.mp4",
        fps_num=50,
        fps_den=1,
        duration_frames=100,
        width=1920,
        height=1080,
        detector={"name": "test", "params": {}},
        library={"scenedetect": "test", "opencv": "test"},
        shots=(
            Shot(id="camera-a-shot-1", media_id="camera-a", start_frame=0, end_frame=40),
            Shot(id="camera-a-shot-2", media_id="camera-a", start_frame=40, end_frame=100),
        ),
    )
    path.write_text(
        json.dumps(
            {
                "schema": "wedding-shots/1",
                "media_count": 1,
                "media": [document.model_dump(mode="json", by_alias=True)],
            }
        ),
        encoding="utf-8",
    )


def test_edl_build_command_writes_valid_edl_without_changing_source(tmp_path: Path) -> None:
    config, src, out = _protection_config(tmp_path)
    source_before = (src / "a.txt").read_bytes()
    shots_path = out / "shots.json"
    _write_shots_aggregate(shots_path)

    result = runner.invoke(
        app,
        ["edl", "build", "--shots", str(shots_path), "--config", str(config)],
    )

    assert result.exit_code == 0, result.output
    assert "Sahnalar: 2 ta" in result.output
    output_lines = [line.strip() for line in result.output.splitlines() if "edl.json" in line]
    assert output_lines
    output_path = Path(output_lines[0].split("EDL:")[-1].strip())
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    edl = EDL.model_validate(payload)
    assert len(edl.items) == 2
    assert edl.total_frames == 50
    assert (src / "a.txt").read_bytes() == source_before
    assert shots_path.is_file()


def test_edl_build_rejects_invalid_shots_schema(tmp_path: Path) -> None:
    config, _, out = _protection_config(tmp_path)
    shots_path = out / "bad-shots.json"
    shots_path.write_text(json.dumps({"schema": "wrong", "media_count": 0, "media": []}))

    result = runner.invoke(
        app,
        ["edl", "build", "--shots", str(shots_path), "--config", str(config)],
    )

    assert result.exit_code == 1
    assert "EDL build xatosi" in result.output


def test_edl_build_rejects_input_outside_approved_roots(tmp_path: Path) -> None:
    config, _, _ = _protection_config(tmp_path)
    outside = tmp_path / "outside-shots.json"
    _write_shots_aggregate(outside)

    result = runner.invoke(
        app,
        ["edl", "build", "--shots", str(outside), "--config", str(config)],
    )

    assert result.exit_code == 2
    assert "tasdiqlangan" in result.output


def test_ai_core_command_is_registered() -> None:
    result = runner.invoke(app, ["core-run", "--help"])
    assert result.exit_code == 0
    assert "--index" in result.output
    assert "--profile" in result.output
