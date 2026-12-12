"""Tkinter dark studio theme and brand splash helpers for Studio AI."""

from __future__ import annotations

import contextlib
import tkinter as tk
from tkinter import ttk

__all__ = ["THEME", "apply_studio_theme", "show_splash"]

THEME: dict[str, str] = {
    "bg": "#101114",
    "surface": "#16181d",
    "surface_2": "#1d2027",
    "border": "#2a2e37",
    "text": "#f5f7fa",
    "muted": "#949aa6",
    "accent": "#0ea5e9",
    "accent_hover": "#38bdf8",
    "good": "#34d399",
    "warn": "#f59e0b",
}


def apply_studio_theme(root: tk.Tk) -> None:
    """Configure the Minimal Cinema Stage ttk palette on the root window."""
    bg = THEME["bg"]
    surface = THEME["surface"]
    surface_2 = THEME["surface_2"]
    border = THEME["border"]
    text = THEME["text"]
    muted = THEME["muted"]
    accent = THEME["accent"]

    root.configure(bg=bg)
    style = ttk.Style(root)
    with contextlib.suppress(tk.TclError):
        style.theme_use("clam")
    style.configure("TFrame", background=bg)
    style.configure("Panel.TFrame", background=surface)
    style.configure("Surface.TFrame", background=surface)
    style.configure("Inset.TFrame", background=surface_2)
    style.configure("TLabel", background=bg, foreground=text, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
    style.configure("Card.TLabel", background=surface, foreground=text, font=("Segoe UI", 10))
    style.configure("CardMuted.TLabel", background=surface, foreground=muted, font=("Segoe UI", 9))
    style.configure(
        "Section.TLabel", background=surface, foreground=text, font=("Segoe UI", 11, "bold")
    )
    style.configure(
        "PanelTitle.TLabel",
        background=surface,
        foreground=text,
        font=("Segoe UI", 12, "bold"),
    )
    style.configure("Hero.TLabel", background=bg, foreground=text, font=("Segoe UI", 22, "bold"))
    style.configure(
        "Accent.TButton",
        font=("Segoe UI", 10, "bold"),
        padding=(14, 10),
        background=accent,
        foreground="#06121b",
        borderwidth=0,
    )
    style.map(
        "Accent.TButton",
        background=[("active", THEME["accent_hover"]), ("disabled", "#25303d")],
        foreground=[("disabled", "#687385")],
    )
    style.configure(
        "TButton",
        font=("Segoe UI", 9),
        padding=(12, 8),
        background=surface_2,
        foreground=text,
        borderwidth=1,
        bordercolor=border,
    )
    style.map(
        "TButton",
        background=[("active", "#262b35"), ("disabled", "#181a20")],
        foreground=[("disabled", "#5c6473")],
    )
    style.configure(
        "Nav.TButton",
        font=("Segoe UI", 9),
        padding=(12, 10),
        anchor="w",
        background=surface,
        foreground=muted,
        borderwidth=0,
    )
    style.map(
        "Nav.TButton",
        background=[("active", surface_2)],
        foreground=[("active", text)],
    )
    style.configure(
        "NavActive.TButton",
        font=("Segoe UI", 9, "bold"),
        padding=(12, 10),
        anchor="w",
        background="#1a2634",
        foreground=text,
        borderwidth=0,
    )
    style.map(
        "NavActive.TButton",
        background=[("active", "#213144")],
    )
    style.configure(
        "TRadiobutton",
        background=surface,
        foreground=text,
        font=("Segoe UI", 9),
    )
    style.configure(
        "TCombobox",
        fieldbackground=surface_2,
        background=surface_2,
        foreground=text,
        arrowcolor=text,
        bordercolor=border,
        padding=8,
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", surface_2)],
        foreground=[("readonly", text)],
    )
    style.configure(
        "TProgressbar",
        background=accent,
        troughcolor=surface_2,
        bordercolor=border,
        thickness=8,
    )
    style.configure(
        "Treeview",
        background=surface_2,
        fieldbackground=surface_2,
        foreground=text,
        rowheight=36,
        borderwidth=0,
        font=("Segoe UI", 9),
    )
    style.configure(
        "Treeview.Heading",
        background="#1a1d24",
        foreground="#cbd3e1",
        font=("Segoe UI", 9, "bold"),
        padding=(10, 9),
        relief="flat",
    )
    style.map(
        "Treeview",
        background=[("selected", "#1d3549")],
        foreground=[("selected", "#ffffff")],
    )


def show_splash(root: tk.Tk) -> None:
    """Show a clean Minimal Cinema Stage splash before the main editor window."""
    root.withdraw()
    splash = tk.Toplevel(root)
    splash.overrideredirect(True)
    splash.configure(bg=THEME["bg"])
    width, height = 560, 320
    x = (splash.winfo_screenwidth() - width) // 2
    y = (splash.winfo_screenheight() - height) // 2
    splash.geometry(f"{width}x{height}+{x}+{y}")
    canvas = tk.Canvas(
        splash,
        width=width,
        height=height,
        bg=THEME["bg"],
        highlightthickness=1,
        highlightbackground=THEME["border"],
    )
    canvas.pack(fill="both", expand=True)
    canvas.create_rectangle(0, 0, 5, height, fill=THEME["accent"], outline="")
    canvas.create_oval(345, 45, 595, 295, outline="#18222e", width=2)
    canvas.create_oval(385, 85, 555, 255, outline="#1f3447", width=2)
    canvas.create_oval(425, 125, 515, 215, outline=THEME["accent"], width=2)
    canvas.create_polygon(0, 260, 560, 195, 560, 320, 0, 320, fill=THEME["surface"], outline="")
    canvas.create_text(
        42, 96, anchor="w", text="STUDIO AI", fill=THEME["text"], font=("Segoe UI", 28, "bold")
    )
    canvas.create_text(
        44,
        138,
        anchor="w",
        text="KARIMOV PRODUCTION",
        fill=THEME["accent"],
        font=("Segoe UI", 10, "bold"),
    )
    canvas.create_line(44, 166, 240, 166, fill=THEME["border"], width=2)
    canvas.create_text(
        44,
        192,
        anchor="w",
        text="MAHALLIY AI MONTAJ TIZIMI",
        fill=THEME["muted"],
        font=("Segoe UI", 8, "bold"),
    )
    canvas.create_text(
        width - 22,
        height - 17,
        anchor="e",
        text="ISHGA TUSHIRILMOQDA",
        fill=THEME["muted"],
        font=("Segoe UI", 7, "bold"),
    )

    def finish_splash() -> None:
        splash.destroy()
        root.deiconify()

    splash.after(2200, finish_splash)
