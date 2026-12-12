"""``cli`` uchun qo'shimcha testlar: xato yo'llari, sub-buyruqlar va exit code'lar.

Bu fayl mavjud ``test_cli.py`` ni **to'ldiradi** (o'chirmaydi yoki zaiflashtirmaydi)
va faqat sintetik ma'lumot bilan ishlaydi: haqiqiy media, Premiere yoki tarmoq
ishlatilmaydi.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
import typer
from typer.testing import CliRunner

from wedding_editor import cli as cli_mod
from wedding_editor.analysis.shots_io import ShotsDocument
from wedding_editor.cli import app
from wedding_editor.core.errors import (
    AuditIntegrityError,
    ConfigError,
    MediaError,
    PlanError,
)
from wedding_editor.core.models import Shot

runner = CliRunner()

_INDEX_SCHEMA = "wedding-media-index/1"
_SHOTS_SCHEMA = "wedding-shots/1"


# --- yordamchilar -----------------------------------------------------------


def _dirs(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "manba"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    return source, output


def _write_config(
    tmp_path: Path,
    source: Path | None,
    output: Path,
    *,
    tools: Path | None = None,
) -> Path:
    """Sintetik YAML konfiguratsiya; ``project_root`` tmp ichida qoladi."""
    lines = [f"project_root: {tmp_path.as_posix()}"]
    if source is not None:
        lines.append(f"source_roots:\n  - {source.as_posix()}")
    lines.append(f"output_root: {output.as_posix()}")
    if tools is not None:
        lines.append(f"tools_dir: {tools.as_posix()}")
    path = tmp_path / "config.yaml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _inventory(output: Path, source: Path, name: str = "clip.mp4") -> Path:
    """Haqiqiy fayl + unga mos FFprobe inventar JSON (sintetik)."""
    target = source / "cam" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"0123456789")
    payload = {
        "report_type": "READ_ONLY_MEDIA_TECHNICAL_INVENTORY",
        "source_root": str(source),
        "files_found": 1,
        "created_local": "2026-11-14T07:00:00",
        "files": [
            {
                "source_relative_path": f"cam/{name}",
                "format": {
                    "filename": str(target),
                    "size": "10",
                    "duration": "2.0",
                    "format_name": "mov,mp4",
                    "bit_rate": "1000",
                },
                "streams": [{"index": 0, "codec_type": "video", "width": 1920, "height": 1080}],
            }
        ],
    }
    path = output / "inventory.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _write_shots(output: Path, *, media_count: int = 1, media: list[dict] | None = None) -> Path:
    document = ShotsDocument(
        media_id="camera-a",
        relative_path="camera-a.mp4",
        fps_num=25,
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
    if media is None:
        media = [document.model_dump(mode="json", by_alias=True)]
    path = output / "shots.json"
    path.write_text(
        json.dumps({"schema": _SHOTS_SCHEMA, "media_count": media_count, "media": media}),
        encoding="utf-8",
    )
    return path


class _RecordingWriter:
    """``SafeWriter`` o'rnini bosuvchi: hech narsa haqiqiy diskka yozilmaydi."""

    def __init__(
        self,
        root: Path,
        *,
        fail_ensure: bool = False,
        write_error: Exception | None = None,
    ) -> None:
        self.root = Path(root)
        self._fail_ensure = fail_ensure
        self._write_error = write_error
        self.written: list[str] = []
        self.ensure_calls = 0

    def ensure_root(self, *, fresh: bool = False) -> Path:
        self.ensure_calls += 1
        assert fresh is True
        if self._fail_ensure:
            raise FileExistsError(self.root.name)
        return self.root

    def ensure_dir(self, name: str) -> Path:
        return self.root / name

    def path(self, name: str) -> Path:
        return self.root / name

    def write_json(self, name: str, payload: object) -> Path:
        if self._write_error is not None:
            raise self._write_error
        self.written.append(name)
        return self.root / name


def _install_writer_factory(
    monkeypatch: pytest.MonkeyPatch,
    *,
    fail_times: int = 0,
    write_error: Exception | None = None,
) -> list[_RecordingWriter]:
    created: list[_RecordingWriter] = []

    def factory(root: Path) -> _RecordingWriter:
        writer = _RecordingWriter(
            Path(root),
            fail_ensure=len(created) < fail_times,
            write_error=write_error,
        )
        created.append(writer)
        return writer

    monkeypatch.setattr(cli_mod, "SafeWriter", factory)
    return created


# --- _force_utf8_streams ----------------------------------------------------


class _RecordingStream:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict[str, str]] = []
        self._error = error

    def reconfigure(self, **kwargs: str) -> None:
        if self._error is not None:
            raise self._error
        self.calls.append(dict(kwargs))


def test_force_utf8_streams_reconfigures_stdout_and_stderr(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out, err = _RecordingStream(), _RecordingStream()
    monkeypatch.setattr(cli_mod.sys, "stdout", out)
    monkeypatch.setattr(cli_mod.sys, "stderr", err)

    cli_mod._force_utf8_streams()

    expected = [{"encoding": "utf-8", "errors": "replace"}]
    assert out.calls == expected
    assert err.calls == expected


def test_force_utf8_streams_skips_missing_or_failing_streams(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    err = _RecordingStream(error=OSError("yopilgan"))
    monkeypatch.setattr(cli_mod.sys, "stdout", object())  # reconfigure yo'q
    monkeypatch.setattr(cli_mod.sys, "stderr", err)

    cli_mod._force_utf8_streams()  # xato ko'tarilmasligi shart

    assert err.calls == []


# --- _load_config_or_exit / _build_policy_or_exit ---------------------------


def test_load_config_or_exit_exits_two_on_bad_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def boom(_path: Path | None = None) -> None:
        raise ConfigError("fayl yo'q")

    monkeypatch.setattr(cli_mod, "load_config", boom)

    with pytest.raises(typer.Exit) as info:
        cli_mod._load_config_or_exit(tmp_path / "missing.yaml")

    assert info.value.exit_code == 2


def test_build_policy_or_exit_rejects_missing_output_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = cli_mod.AppConfig(project_root=tmp_path, source_roots=(), output_root=None)
    with pytest.raises(typer.Exit) as info:
        cli_mod._build_policy_or_exit(config)

    assert info.value.exit_code == 2


def test_build_policy_or_exit_exits_two_on_layout_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _source, output = _dirs(tmp_path)
    config = cli_mod.AppConfig(
        project_root=tmp_path,
        source_roots=(tmp_path / "yo-q",),  # mavjud emas -> ConfigError
        output_root=output,
    )

    with pytest.raises(typer.Exit) as info:
        cli_mod._build_policy_or_exit(config)

    assert info.value.exit_code == 2


def test_build_policy_or_exit_registers_tools_and_hook(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    installed: list[object] = []
    monkeypatch.setattr(cli_mod, "install_runtime_audit_hook", installed.append)
    config = cli_mod.AppConfig(
        project_root=tmp_path,
        source_roots=(source,),
        output_root=output,
        tools_dir=tools,
    )

    policy = cli_mod._build_policy_or_exit(config)

    assert policy.tools_dir == tools.resolve()
    assert installed == [policy]


# --- _claim_run_dir ---------------------------------------------------------


def test_claim_run_dir_retries_after_collision(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _source, output = _dirs(tmp_path)
    created = _install_writer_factory(monkeypatch, fail_times=1)
    monkeypatch.setattr(cli_mod, "new_run_dir", lambda root: Path(root) / "run-x")

    writer = cli_mod._claim_run_dir(output)

    assert len(created) == 2
    assert isinstance(writer, _RecordingWriter)
    assert writer.ensure_calls == 1


def test_claim_run_dir_gives_up_after_five_collisions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _source, output = _dirs(tmp_path)
    created = _install_writer_factory(monkeypatch, fail_times=99)
    monkeypatch.setattr(cli_mod, "new_run_dir", lambda root: Path(root) / "run-x")

    with pytest.raises(typer.Exit) as info:
        cli_mod._claim_run_dir(output)

    assert info.value.exit_code == 2
    assert len(created) == 5


# --- ingest build ----------------------------------------------------------


def test_ingest_build_writes_metadata_index(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    inventory = _inventory(output, source)

    result = runner.invoke(
        app, ["ingest", "build", "--inventory", str(inventory), "--config", str(config)]
    )

    assert result.exit_code == 0, result.output
    assert "media_index.json" in result.output
    assert "1 ta fayl" in result.output


def test_ingest_build_retries_when_output_dir_exists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    inventory = _inventory(output, source)
    created = _install_writer_factory(monkeypatch, fail_times=1)

    result = runner.invoke(
        app, ["ingest", "build", "--inventory", str(inventory), "--config", str(config)]
    )

    assert result.exit_code == 0, result.output
    assert len(created) == 2
    assert created[1].written == ["media_index.json"]


def test_ingest_build_exits_two_when_all_names_taken(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    inventory = _inventory(output, source)
    _install_writer_factory(monkeypatch, fail_times=99)

    result = runner.invoke(
        app, ["ingest", "build", "--inventory", str(inventory), "--config", str(config)]
    )

    assert result.exit_code == 2
    assert "Ingest papkasini yaratib bo'lmadi" in result.output


def test_ingest_build_reports_index_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    inventory = _inventory(output, source)

    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise MediaError("inventar buzilgan")

    monkeypatch.setattr(cli_mod, "write_media_index", boom)

    result = runner.invoke(
        app, ["ingest", "build", "--inventory", str(inventory), "--config", str(config)]
    )

    assert result.exit_code == 1
    assert "Ingest xatosi: inventar buzilgan" in result.output


# --- protect status --------------------------------------------------------


def test_protect_status_without_sources_reports_missing(tmp_path: Path) -> None:
    _source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, None, output)

    result = runner.invoke(app, ["protect", "status", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert "ko'rsatilmagan" in result.output


def test_protect_status_prints_tools_dir(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    config = _write_config(tmp_path, source, output, tools=tools)

    result = runner.invoke(app, ["protect", "status", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert "Tools:" in result.output
    # CLI yo'lni kichik harflarda chop etadi (Windows ko'rinishi) — registrga bog'liq emas.
    assert str(tools.resolve()).lower() in result.output.lower()


# --- protect manifest / verify / audit-verify ------------------------------


def test_protect_manifest_warns_when_no_source_files(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)  # bo'sh manba
    config = _write_config(tmp_path, source, output)

    result = runner.invoke(app, ["protect", "manifest", "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert "manba fayllari topilmadi" in result.output
    assert "Manifest: 0 fayl hashi yozildi." in result.output


def test_protect_manifest_reports_session_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    (source / "a.txt").write_bytes(b"AAA")
    config = _write_config(tmp_path, source, output)

    class _FailingSession:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def begin(self) -> object:
            raise MediaError("manifest yozilmadi")

    monkeypatch.setattr(cli_mod, "ManifestSession", _FailingSession)

    result = runner.invoke(app, ["protect", "manifest", "--config", str(config)])

    assert result.exit_code == 1
    assert "Manifest xatosi: manifest yozilmadi" in result.output


def test_protect_verify_reports_broken_audit_chain(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    (output / "run-20260101-000000").mkdir()
    config = _write_config(tmp_path, source, output)

    def boom(*_args: object, **_kwargs: object) -> object:
        raise AuditIntegrityError("zanjir buzilgan")

    monkeypatch.setattr(cli_mod, "AuditLog", boom)

    result = runner.invoke(app, ["protect", "verify", "--config", str(config)])

    assert result.exit_code == 1
    assert "Audit zanjiri buzilgan" in result.output


def test_protect_verify_reports_verification_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    (output / "run-20260101-000000").mkdir()
    config = _write_config(tmp_path, source, output)

    def boom(_run: Path) -> object:
        raise MediaError("manifest o'qilmadi")

    monkeypatch.setattr(cli_mod, "verify_run", boom)

    result = runner.invoke(app, ["protect", "verify", "--config", str(config)])

    assert result.exit_code == 2
    assert "Tekshiruv xatosi: manifest o'qilmadi" in result.output


def test_protect_audit_verify_reports_missing_audit_log(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    (output / "run-20260101-000000").mkdir()  # audit fayli yo'q
    config = _write_config(tmp_path, source, output)

    result = runner.invoke(app, ["protect", "audit-verify", "--config", str(config)])

    assert result.exit_code == 2
    assert "Audit topilmadi" in result.output


# --- analysis detect -------------------------------------------------------


def _media_index_with(output: Path, extensions: list[str]) -> Path:
    path = output / "media_index.json"
    path.write_text(
        json.dumps({"files": [{"extension": ext} for ext in extensions]}),
        encoding="utf-8",
    )
    return path


def test_analysis_detect_dry_run_counts_videos_without_writing(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".MP4", ".mov", ".jpg", ".wav"])
    before = sorted(p.name for p in output.iterdir())

    result = runner.invoke(
        app,
        ["analysis", "detect", "--index", str(index), "--config", str(config), "--dry-run"],
    )

    assert result.exit_code == 0, result.output
    assert "DRY-RUN: 2 ta video indeksdan tanlandi." in result.output
    assert "hech qanday fayl yozilmadi" in result.output
    assert sorted(p.name for p in output.iterdir()) == before


def test_analysis_detect_dry_run_applies_limit(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4", ".mov", ".mkv"])

    result = runner.invoke(
        app,
        [
            "analysis",
            "detect",
            "--index",
            str(index),
            "--config",
            str(config),
            "--dry-run",
            "--limit",
            "1",
        ],
    )

    assert result.exit_code == 0, result.output
    assert "DRY-RUN: 1 ta video" in result.output


def test_analysis_detect_dry_run_rejects_broken_index(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = output / "media_index.json"
    index.write_text("{not json", encoding="utf-8")

    result = runner.invoke(
        app,
        ["analysis", "detect", "--index", str(index), "--config", str(config), "--dry-run"],
    )

    assert result.exit_code == 2
    assert "Index xatosi" in result.output


def test_analysis_detect_runs_scene_detection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])
    seen: dict[str, object] = {}

    def fake_detect(path: Path, **kwargs: object) -> dict[str, object]:
        seen["index"] = path
        seen["limit"] = kwargs.get("limit")
        return {"completed": 2, "requested": 3, "failed": ["camera-b"]}

    monkeypatch.setattr(cli_mod, "run_scene_detection", fake_detect)

    result = runner.invoke(
        app,
        ["analysis", "detect", "--index", str(index), "--config", str(config), "--limit", "3"],
    )

    assert result.exit_code == 0, result.output
    assert seen["index"] == index
    assert seen["limit"] == 3
    assert "Yakunlandi: 2/3" in result.output
    assert "Xatolar: 1" in result.output


def test_analysis_detect_reports_busy_run_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])
    _install_writer_factory(monkeypatch, fail_times=99)

    result = runner.invoke(
        app, ["analysis", "detect", "--index", str(index), "--config", str(config)]
    )

    assert result.exit_code == 2
    assert "Run papkasi band" in result.output


def test_analysis_detect_reports_detection_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])

    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise MediaError("scenedetect o'rnatilmagan")

    monkeypatch.setattr(cli_mod, "run_scene_detection", boom)

    result = runner.invoke(
        app, ["analysis", "detect", "--index", str(index), "--config", str(config)]
    )

    assert result.exit_code == 1
    assert "Scene Detection xatosi" in result.output


# --- edl build -------------------------------------------------------------


def test_edl_build_rejects_media_count_mismatch(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output, media_count=2)

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 1
    assert "media_count qiymati media ro'yxati uzunligiga mos emas" in result.output


def test_edl_build_rejects_empty_media_list(tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output, media_count=0, media=[])

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 1
    assert "bo'lmagan 'media' ro'yxati" in result.output


def test_edl_build_reports_planner_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output)

    def boom(*_args: object, **_kwargs: object) -> object:
        raise PlanError("sahnalar mos emas")

    monkeypatch.setattr(cli_mod, "build_edl", boom)

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 1
    assert "EDL build xatosi: sahnalar mos emas" in result.output


def test_edl_build_retries_when_output_dir_exists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output)
    created = _install_writer_factory(monkeypatch, fail_times=1)

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert len(created) == 2
    assert created[1].written == ["edl.json"]


def test_edl_build_exits_two_when_all_names_taken(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output)
    _install_writer_factory(monkeypatch, fail_times=99)

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 2
    assert "EDL output papkasini yaratib bo'lmadi" in result.output


def test_edl_build_reports_write_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    shots = _write_shots(output)
    _install_writer_factory(monkeypatch, write_error=MediaError("disk to'la"))

    result = runner.invoke(app, ["edl", "build", "--shots", str(shots), "--config", str(config)])

    assert result.exit_code == 1
    assert "EDL yozish xatosi: disk to'la" in result.output


# --- auto ------------------------------------------------------------------


def _auto_report(output: Path) -> dict[str, object]:
    return {
        "premiere_xml": str(output / "auto" / "premiere_import.xml"),
        "source_files": 4,
        "shots": 12,
        "timeline_items": 9,
        "duration_seconds": 42.5,
    }


def test_auto_command_prints_report(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])
    monkeypatch.setattr(cli_mod, "run_auto_pipeline", lambda *_a, **_k: _auto_report(output))

    result = runner.invoke(app, ["auto", "--index", str(index), "--config", str(config)])

    assert result.exit_code == 0, result.output
    assert "Avtomatik montaj paketi tayyor" in result.output
    assert "Davomiyligi: 42.50 soniya" in result.output
    assert "auto_report.json" in result.output


def test_auto_command_reports_pipeline_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])

    def boom(*_args: object, **_kwargs: object) -> dict[str, object]:
        raise MediaError("tahlil muvaffaqiyatsiz")

    monkeypatch.setattr(cli_mod, "run_auto_pipeline", boom)

    result = runner.invoke(app, ["auto", "--index", str(index), "--config", str(config)])

    assert result.exit_code == 1
    assert "Avtomatik montaj tayyorlanmadi" in result.output


# --- bridge ----------------------------------------------------------------


class _FakeBridge:
    def __init__(self, output: Path, *, fail: bool = False) -> None:
        self.output = output
        self.token = "synthetic-token"
        self.stopped = False
        self.port: int | None = None
        self._fail = fail

    def start(self, host: str = "127.0.0.1", port: int = 8765) -> tuple[str, int]:
        if self._fail:
            raise OSError("port band")
        self.port = port
        return (host, port)

    def stop(self) -> None:
        self.stopped = True


def test_bridge_command_starts_serves_and_stops_on_interrupt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    bridge = _FakeBridge(output)
    monkeypatch.setattr(cli_mod, "PremiereBridge", lambda _root: bridge)

    def interrupt(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep", interrupt)

    result = runner.invoke(app, ["bridge", "--config", str(config), "--port", "9010"])

    assert result.exit_code == 0, result.output
    assert bridge.port == 9010
    assert bridge.stopped is True
    assert "Bridge to'xtatilmoqda" in result.output


def test_bridge_command_reports_bind_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    monkeypatch.setattr(cli_mod, "PremiereBridge", lambda _root: _FakeBridge(output, fail=True))

    result = runner.invoke(app, ["bridge", "--config", str(config)])

    assert result.exit_code == 1
    assert "Premiere Bridge ishga tushmadi" in result.output


# --- gui / main ------------------------------------------------------------


def test_gui_wrapper_delegates_to_launch_gui(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from wedding_editor import gui as gui_mod

    calls: list[Path | None] = []
    monkeypatch.setattr(gui_mod, "launch_gui", calls.append)

    cli_mod.gui(tmp_path / "config.yaml")

    assert calls == [tmp_path / "config.yaml"]


def test_main_runs_app(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(cli_mod, "_force_utf8_streams", lambda: seen.append("utf8"))
    monkeypatch.setattr(cli_mod, "app", lambda: seen.append("app"))

    cli_mod.main()

    assert seen == ["utf8", "app"]


def test_main_turns_editor_error_into_exit_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_mod, "_force_utf8_streams", lambda: None)

    def boom() -> None:
        raise MediaError("kutilmagan xato")

    monkeypatch.setattr(cli_mod, "app", boom)

    with pytest.raises(SystemExit) as info:
        cli_mod.main()

    assert info.value.code == 1



def test_license_status_reports_not_activated_without_token(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "license",
            "status",
            "--license-dir",
            str(tmp_path / "lic"),
            "--device-id",
            "device-test-001",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "not_activated" in result.output
    assert "Loyihalarni ochish: True" in result.output


def test_auto_enforce_license_blocks_when_not_activated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from wedding_editor.licensing.models import LicenseDecision

    source, output = _dirs(tmp_path)
    config = _write_config(tmp_path, source, output)
    index = _media_index_with(output, [".mp4"])
    monkeypatch.setattr(
        cli_mod,
        "evaluate_local_license",
        lambda **_kw: LicenseDecision(state="not_activated", reason="activation_required"),
    )
    result = runner.invoke(
        app,
        ["auto", "--index", str(index), "--config", str(config), "--enforce-license"],
    )
    assert result.exit_code == 1
    assert "Litsenziya ruxsati yo'q" in result.output
