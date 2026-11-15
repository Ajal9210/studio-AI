"""``config`` uchun unit testlar — YAML yuklash va validatsiya."""

from __future__ import annotations

from pathlib import Path

import pytest

from wedding_editor.core.config import PROJECT_ROOT, AppConfig, load_config
from wedding_editor.core.errors import ConfigError


class TestDefaults:
    def test_pinned_tools_path(self) -> None:
        cfg = AppConfig()
        assert cfg.ffmpeg_dir == PROJECT_ROOT / "tools" / "ffmpeg" / "bin"
        assert cfg.ffmpeg_exe.name == "ffmpeg.exe"
        assert cfg.ffprobe_exe.name == "ffprobe.exe"

    def test_export_defaults_are_full_hd(self) -> None:
        cfg = AppConfig()
        assert cfg.export.width == 1920
        assert cfg.export.height == 1080
        assert cfg.export.sequence_fps_num == 25

    def test_tools_dir_override(self, tmp_path: Path) -> None:
        cfg = AppConfig(tools_dir=tmp_path)
        assert cfg.ffmpeg_exe == tmp_path / "ffmpeg.exe"


class TestYamlLoading:
    def test_values_are_loaded(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("export:\n  width: 3840\n  height: 2160\n", encoding="utf-8")

        cfg = load_config(path)

        assert cfg.export.width == 3840
        assert cfg.export.height == 2160
        assert cfg.export.audio_rate == 48000  # default saqlanadi

    def test_empty_file_gives_defaults(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("", encoding="utf-8")
        assert load_config(path).export.width == 1920

    def test_unknown_key_is_rejected(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("nomalum_kalit: 1\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError):
            load_config(tmp_path / "yoq.yaml")

    def test_broken_yaml_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("export: [yopilmagan\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)

    def test_non_mapping_root_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("- 1\n- 2\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)

    def test_invalid_value_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("export:\n  width: 0\n", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(path)


class TestProtectionRoles:
    """Manba va output rollari konfiguratsiya darajasida ajratilishi shart."""

    def test_sources_default_to_empty(self) -> None:
        assert AppConfig().source_roots == ()

    def test_disjoint_layout_is_accepted(self, tmp_path: Path) -> None:
        src = tmp_path / "manba"
        out = tmp_path / "output"
        src.mkdir()
        out.mkdir()

        cfg = AppConfig(source_roots=(src,), output_root=out)

        assert cfg.source_roots == (src,)
        assert cfg.output_root == out

    def test_output_inside_source_is_rejected(self, tmp_path: Path) -> None:
        src = tmp_path / "manba"
        src.mkdir()

        with pytest.raises(ValueError):
            AppConfig(source_roots=(src,), output_root=src / "output")

    def test_source_inside_output_is_rejected(self, tmp_path: Path) -> None:
        out = tmp_path / "output"
        nested = out / "manba"
        nested.mkdir(parents=True)

        with pytest.raises(ValueError):
            AppConfig(source_roots=(nested,), output_root=out)

    def test_drive_root_output_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            AppConfig(output_root=Path(tmp_path.anchor))

    def test_yaml_sources_are_loaded(self, tmp_path: Path) -> None:
        src = tmp_path / "manba"
        out = tmp_path / "output"
        src.mkdir()
        out.mkdir()
        path = tmp_path / "c.yaml"
        path.write_text(
            f"source_roots:\n  - {src.as_posix()}\noutput_root: {out.as_posix()}\n",
            encoding="utf-8",
        )

        cfg = load_config(path)

        assert len(cfg.source_roots) == 1
        assert cfg.output_root == out


class TestOverrides:
    def test_overrides_merge_with_yaml(self, tmp_path: Path) -> None:
        path = tmp_path / "c.yaml"
        path.write_text("export:\n  width: 3840\n  height: 2160\n", encoding="utf-8")

        cfg = load_config(path, overrides={"export": {"width": 1280, "height": 720}})

        assert cfg.export.width == 1280
        assert cfg.export.sequence_fps_num == 25  # default saqlanadi
