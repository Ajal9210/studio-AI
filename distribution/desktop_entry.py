"""Windows desktop entry point with zero-question first-run setup."""
from __future__ import annotations

import json
import logging
import os
import tkinter as tk
from pathlib import Path
from tkinter import messagebox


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


def _ensure_first_run_config() -> Path:
    config_path = _user_config_path()
    if not config_path.exists():
        output_root = _default_output_root()
        output_root.mkdir(parents=True, exist_ok=True)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = (
            "source_roots: []\n"
            "output_root: " + json.dumps(str(output_root), ensure_ascii=False) + "\n"
        )
        temporary = config_path.with_suffix(".yaml.tmp")
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, config_path)
        logging.info("Created default config; output directory: %s", output_root)

    # The first-run guide remains available from the app menu, but must not
    # interrupt a one-click launch with a modal dialog, including upgrades.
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
