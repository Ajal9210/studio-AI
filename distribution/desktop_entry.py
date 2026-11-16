"""Windows desktop beta first-run setup and GUI entry point."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox


def _user_config_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "StudioAI" / "config.yaml"


def main() -> None:
    config_path = _user_config_path()
    if not config_path.exists():
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            "Studio AI | Birinchi sozlash",
            "Studio AI natijalarni saqlaydigan alohida papkani tanlang. "
            "Asl foto, video va audio fayllaringiz o‘zgartirilmaydi.",
            parent=root,
        )
        selected = filedialog.askdirectory(
            title="Studio AI natijalari uchun papkani tanlang",
            mustexist=False,
            parent=root,
        )
        if not selected:
            root.destroy()
            return
        output_root = Path(selected).expanduser().resolve()
        output_root.mkdir(parents=True, exist_ok=True)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(
            "source_roots: []\\noutput_root: "
            + json.dumps(str(output_root), ensure_ascii=False)
            + "\\n",
            encoding="utf-8",
        )
        root.destroy()

    from wedding_editor.gui import launch_gui

    try:
        launch_gui(config_path)
    except Exception as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Studio AI ishga tushmadi",
            f"Dastur ishga tushishda xatoga uchradi:\\n\\n{exc}",
            parent=root,
        )
        root.destroy()
        raise


if __name__ == "__main__":
    main()
