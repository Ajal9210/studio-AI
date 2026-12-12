"""Windows desktop entry point with automatic, repairable first-run setup."""

from __future__ import annotations

import logging
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

import yaml


def _app_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "StudioAI"


def _user_config_path() -> Path:
    return _app_data_dir() / "config.yaml"


def _default_output_root() -> Path:
    home = Path(os.environ.get("USERPROFILE", str(Path.home())))
    return home / "Videos" / "Studio AI Output"


def _configure_logging() -> None:
    log_dir = _app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_dir / "startup.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        encoding="utf-8",
    )


def _write_config(config_path: Path, data: dict[str, object]) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = config_path.with_suffix(".yaml.tmp")
    temporary.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    os.replace(temporary, config_path)


def _ensure_first_run_config() -> Path:
    config_path = _user_config_path()
    data: dict[str, object] = {}
    if config_path.exists():
        try:
            loaded = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            if isinstance(loaded, dict):
                data = loaded
            else:
                logging.warning("Config root was not a mapping; using safe defaults.")
        except (OSError, yaml.YAMLError):
            logging.exception("Existing config could not be read; using safe defaults.")

    configured_root = data.get("output_root")
    output_root = (
        Path(str(configured_root)).expanduser() if configured_root else _default_output_root()
    )

    # A stale drive letter (for example F: after a removable disk is unplugged)
    # must never prevent startup. Keep a valid configured destination; otherwise
    # fall back to the current user's Videos folder and persist the repair.
    drive_root = Path(output_root.anchor) if output_root.anchor else None
    if drive_root is not None and not drive_root.exists():
        logging.warning("Configured output drive is unavailable: %s", output_root)
        output_root = _default_output_root()

    try:
        output_root.mkdir(parents=True, exist_ok=True)
    except OSError:
        logging.exception("Configured output folder could not be created: %s", output_root)
        output_root = _default_output_root()
        output_root.mkdir(parents=True, exist_ok=True)

    if str(configured_root) != str(output_root) or not config_path.exists():
        data["output_root"] = str(output_root)
        data.setdefault("source_roots", [])
        _write_config(config_path, data)
        logging.info("Created/repaired config; output directory: %s", output_root)

    # Never interrupt a one-click launch with an onboarding modal.
    onboarding_marker = _app_data_dir() / "onboarding-v1.done"
    if not onboarding_marker.exists():
        onboarding_marker.parent.mkdir(parents=True, exist_ok=True)
        onboarding_marker.write_text("auto-configured\n", encoding="utf-8")
    return config_path


def main() -> None:
    try:
        _configure_logging()
        config_path = _ensure_first_run_config()
        from wedding_editor.gui import launch_gui

        launch_gui(config_path)
    except Exception as exc:
        logging.exception("Studio AI startup failed")
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Studio AI ishga tushmadi",
            "Dastur ishga tushishda xatoga uchradi. Batafsil ma'lumot "
            "quyidagi log faylda saqlangan:\n\n"
            + str(_app_data_dir() / "logs" / "startup.log")
            + f"\n\nXato: {exc}",
            parent=root,
        )
        root.destroy()
        raise


if __name__ == "__main__":
    main()
