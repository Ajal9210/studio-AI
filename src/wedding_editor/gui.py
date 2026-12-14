"""Lokal Tkinter GUI: loyiha papkalarini boshqarish va diagnostika.

A6 modullashtirishdan keyin bu modul **facade** hamdir: oyna, ishga tushirish
va eski public API qayta eksport qilinadi. Loyiha, media va worker logikasi
``gui_project``, ``gui_media`` va ``gui_workers`` modullariga ajratilgan.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import gui_media
from .automation import run_auto_pipeline
from .core.config import AppConfig, load_config
from .core.creative_profiles import (
    CreativeProfile,
    CreativeProfileCatalog,
    CreativeProfileError,
    load_profile_catalog,
)
from .core.errors import ConfigError, WeddingEditorError
from .core.pinned_tools import load_pinned_tools
from .core.policy import PathRole, ProtectionPolicy, build_policy
from .core.runtime_guard import install_runtime_audit_hook, run_tool
from .core.safe_io import SafeWriter
from .core.source_reader import SourceReader
from .doctor import Check, run_doctor
from .gui_media import (
    _read_media_index,
    _resolve_indexed_source,
    build_video_choices,
    count_video_records,
    summarize_media_index,
)
from .gui_project import (
    LEGACY_PROJECT_SCHEMA,
    PROJECT_SCHEMA,
    _project_rows,
    _slugify,
    create_project,
)
from .gui_render import load_render_job_manifest
from .gui_workers import RenderJobEvent, run_auto_worker, run_render_job_worker, run_render_worker
from .orchestration.contracts import JobRequest
from .orchestration.facade import run_profile_job
from .premiere_bridge import PremiereBridge
from .render.executor import RenderExecutionResult
from .render.plan import RenderJob
from .render.progress import RenderProgress

__all__ = [
    "LEGACY_PROJECT_SCHEMA",
    "PROJECT_SCHEMA",
    "SourceReader",
    "WeddingEditorWindow",
    "_project_rows",
    "_read_media_index",
    "_resolve_indexed_source",
    "_show_splash",
    "_slugify",
    "create_project",
    "launch_gui",
    "load_pinned_tools",
    "render_single_clip_preview",
    "run_tool",
    "summarize_media_index",
]


def render_single_clip_preview(
    index_path: Path,
    media_id: str,
    config: AppConfig,
    policy: ProtectionPolicy,
    *,
    max_duration_seconds: float = 60.0,
) -> Path:
    """Moslik o'rami: media servisga joriy modul dependency'larini uzatadi.

    Chaqiruvchilar ``wedding_editor.gui`` namespace'idagi ``run_tool``,
    ``SourceReader`` va ``load_pinned_tools`` ni almashtira oladi — ular shu
    yerda, chaqiruv vaqtida o'qiladi.
    """
    return gui_media.render_single_clip_preview(
        index_path,
        media_id,
        config,
        policy,
        max_duration_seconds=max_duration_seconds,
        runner=run_tool,
        reader_factory=SourceReader,
        pinned_loader=load_pinned_tools,
    )


class WeddingEditorWindow:
    def __init__(self, root: tk.Tk, config: AppConfig, policy: ProtectionPolicy) -> None:
        self.root, self.config, self.policy = root, config, policy
        self.profile_catalog: CreativeProfileCatalog = load_profile_catalog()
        self.active_profile_id = self.profile_catalog.default_profile
        self.projects: dict[str, tuple[Path, dict[str, str]]] = {}
        self.media_index_path: Path | None = None
        self.video_choice_by_label: dict[str, dict[str, object]] = {}
        self.preview_path: Path | None = None
        self.rendering = False
        self.render_results: queue.Queue[tuple[bool, Path | Exception]] = queue.Queue()
        self.render_thread: threading.Thread | None = None
        self.render_job_manifest_path: Path | None = None
        self.render_job_thread: threading.Thread | None = None
        self.render_job_events: queue.Queue[RenderJobEvent] = queue.Queue()
        self.active_render_job: RenderJob | None = None
        self.render_progress_var = tk.DoubleVar(master=root, value=0.0)
        self.auto_running = False
        self.auto_results: queue.Queue[tuple[bool, dict[str, object] | Exception]] = queue.Queue()
        self.auto_xml_path: Path | None = None
        self.source_xml_path: Path | None = None
        self.auto_thread: threading.Thread | None = None
        self.ai_core_results: queue.Queue[tuple[str, object]] = queue.Queue()
        self.ai_core_thread: threading.Thread | None = None
        self.ai_core_writer: SafeWriter | None = None
        self.premiere_bridge: PremiereBridge | None = None
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.title("Studio AI")
        root.geometry("1080x700")
        root.minsize(900, 600)
        root.configure(bg="#101722")
        style = ttk.Style(root)
        with contextlib.suppress(tk.TclError):
            style.theme_use("clam")
        style.configure("TFrame", background="#101722")
        style.configure("Panel.TFrame", background="#182332")
        style.configure("TLabel", background="#101722", foreground="#e8eef7", font=("Segoe UI", 10))
        style.configure(
            "Muted.TLabel", background="#101722", foreground="#9aabc0", font=("Segoe UI", 9)
        )
        style.configure(
            "Hero.TLabel", background="#101722", foreground="#ffffff", font=("Segoe UI", 23, "bold")
        )
        style.configure(
            "PanelTitle.TLabel",
            background="#182332",
            foreground="#ffffff",
            font=("Segoe UI", 12, "bold"),
        )
        style.configure(
            "Treeview",
            background="#111c2a",
            fieldbackground="#111c2a",
            foreground="#e8eef7",
            rowheight=30,
        )
        style.configure("Treeview.Heading", background="#26374b", foreground="#ffffff")
        style.map("Treeview", background=[("selected", "#245b86")])
        self._build()
        self.refresh_projects()

    def _build(self) -> None:
        bg = "#0b1020"
        surface = "#121a2b"
        surface_2 = "#19243a"
        border = "#26344d"
        text = "#edf3ff"
        muted = "#91a1ba"
        accent = "#7c9cff"
        good = "#45d6a0"
        self.root.configure(bg=bg)

        style = ttk.Style(self.root)
        with contextlib.suppress(tk.TclError):
            style.theme_use("clam")
        style.configure("TFrame", background=bg)
        style.configure("Surface.TFrame", background=surface)
        style.configure("Inset.TFrame", background=surface_2)
        style.configure("TLabel", background=bg, foreground=text, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))
        style.configure("Card.TLabel", background=surface, foreground=text, font=("Segoe UI", 10))
        style.configure(
            "CardMuted.TLabel", background=surface, foreground=muted, font=("Segoe UI", 9)
        )
        style.configure(
            "Section.TLabel", background=surface, foreground=text, font=("Segoe UI", 11, "bold")
        )
        style.configure(
            "Hero.TLabel", background=bg, foreground=text, font=("Segoe UI", 22, "bold")
        )
        style.configure(
            "Accent.TButton",
            font=("Segoe UI", 10, "bold"),
            padding=(14, 10),
            background=accent,
            foreground="#081225",
            borderwidth=0,
        )
        style.map("Accent.TButton", background=[("active", "#9bb2ff"), ("disabled", "#465574")])
        style.configure(
            "TButton",
            font=("Segoe UI", 9),
            padding=(10, 8),
            background=surface_2,
            foreground=text,
            borderwidth=0,
        )
        style.map("TButton", background=[("active", "#2b3b59"), ("disabled", "#202a3d")])
        style.configure(
            "TCombobox",
            fieldbackground=surface_2,
            background=surface_2,
            foreground=text,
            arrowcolor=text,
            padding=8,
        )
        style.map(
            "TCombobox", fieldbackground=[("readonly", surface_2)], foreground=[("readonly", text)]
        )
        style.configure(
            "Treeview",
            background=surface_2,
            fieldbackground=surface_2,
            foreground=text,
            rowheight=34,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background="#202d46",
            foreground="#cbd7ec",
            font=("Segoe UI", 9, "bold"),
            padding=(8, 9),
            relief="flat",
        )
        style.map(
            "Treeview", background=[("selected", "#304a78")], foreground=[("selected", "#ffffff")]
        )

        outer = tk.Frame(self.root, bg=bg)
        outer.pack(fill="both", expand=True, padx=22, pady=18)

        header = tk.Frame(outer, bg=bg)
        header.pack(fill="x", pady=(0, 18))
        brand = tk.Frame(header, bg=bg)
        brand.pack(side="left", fill="x", expand=True)
        tk.Label(brand, text="STUDIO AI", bg=bg, fg=accent, font=("Segoe UI", 9, "bold")).pack(
            anchor="w"
        )
        tk.Label(
            brand,
            text="Professional editing workspace",
            bg=bg,
            fg=text,
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w", pady=(3, 0))
        tk.Label(
            brand,
            text="Loyihalaringiz, media va eksport bir joyda.",
            bg=bg,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))
        status = tk.Frame(header, bg="#12352f", highlightthickness=1, highlightbackground="#20584a")
        status.pack(side="right", anchor="center", padx=(12, 0), pady=8)
        tk.Label(
            status,
            text="?  LOCAL MODE",
            bg="#12352f",
            fg=good,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=9,
        ).pack()

        content = tk.Frame(outer, bg=bg)
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=0, minsize=190)
        content.grid_columnconfigure(1, weight=1, minsize=390)
        content.grid_columnconfigure(2, weight=0, minsize=280)
        content.grid_rowconfigure(0, weight=1)

        sidebar = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(
            sidebar, text="ISH MAYDONI", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(18, 10))
        for label, active in (
            ("?   Loyihalar", True),
            ("?   Media kutubxonasi", False),
            ("?   AI montaj", False),
            ("?   Eksportlar", False),
        ):
            row_bg = "#26385b" if active else surface
            tk.Label(
                sidebar,
                text=label,
                bg=row_bg,
                fg=text if active else muted,
                font=("Segoe UI", 9, "bold" if active else "normal"),
                anchor="w",
                padx=13,
                pady=11,
            ).pack(fill="x", padx=9, pady=2)
        tk.Frame(sidebar, bg=border, height=1).pack(fill="x", padx=14, pady=14)
        tk.Label(
            sidebar, text="XAVFSIZLIK", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(0, 8))
        tk.Label(
            sidebar,
            text="Asl fayllar himoyalangan | Lokal rejim | Cloud uzatish yo'q",
            bg=surface,
            fg=good,
            justify="left",
            anchor="w",
            wraplength=155,
            font=("Segoe UI", 8),
            padx=16,
            pady=5,
        ).pack(fill="x")
        tk.Frame(sidebar, bg=surface).pack(fill="both", expand=True)
        tk.Label(
            sidebar,
            text="STUDIO AI  |  LOCAL EDITION",
            bg=surface,
            fg="#657692",
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=16, pady=16)

        workspace = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        workspace.grid(row=0, column=1, sticky="nsew", padx=5)
        workspace.grid_rowconfigure(2, weight=1)
        workspace.grid_columnconfigure(0, weight=1)
        top = tk.Frame(workspace, bg=surface)
        top.grid(row=0, column=0, sticky="ew", padx=18, pady=(17, 8))
        tk.Label(top, text="Loyihalar", bg=surface, fg=text, font=("Segoe UI", 15, "bold")).pack(
            side="left"
        )
        ttk.Button(top, text="? Yangilash", command=self.refresh_projects).pack(side="right")
        tk.Label(
            workspace,
            text="Har bir ijodiy ish uchun alohida, tartibli loyiha.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 9),
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 12))
        table_wrap = tk.Frame(workspace, bg=surface, padx=14)
        table_wrap.grid(row=2, column=0, sticky="nsew")
        table_wrap.grid_rowconfigure(0, weight=1)
        table_wrap.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_wrap, columns=("created", "status"), show="tree headings", selectmode="browse"
        )
        self.tree.heading("#0", text="LOYIHA")
        self.tree.heading("created", text="YARATILGAN")
        self.tree.heading("status", text="HOLAT")
        self.tree.column("#0", width=220, minwidth=140)
        self.tree.column("created", width=118, minwidth=95)
        self.tree.column("status", width=76, minwidth=65)
        self.tree.grid(row=0, column=0, sticky="nsew")
        buttons = tk.Frame(workspace, bg=surface)
        buttons.grid(row=3, column=0, sticky="ew", padx=18, pady=16)
        ttk.Button(
            buttons, text="+  Yangi loyiha", style="Accent.TButton", command=self.create_dialog
        ).pack(side="left")
        ttk.Button(buttons, text="Loyihani ochish", command=self.open_project).pack(
            side="left", padx=(8, 0)
        )

        inspector = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        inspector.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        inspector.pack_propagate(False)
        tk.Label(
            inspector, text="ISH JARAYONI", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(17, 5))
        tk.Label(
            inspector, text="Media va preview", bg=surface, fg=text, font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=16)
        self.active = tk.Label(
            inspector,
            text="Faol loyiha: hali tanlanmagan",
            bg=surface_2,
            fg="#c4d2e8",
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=238,
            padx=12,
            pady=11,
        )
        self.active.pack(fill="x", padx=14, pady=(13, 12))
        ttk.Button(inspector, text="Media indeksini tanlash", command=self.select_media_index).pack(
            fill="x", padx=14, pady=(0, 8)
        )
        self.media_status = tk.Label(
            inspector,
            text="Indeks ulanmagan. Faqat JSON metadata o?qiladi.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 8),
            justify="left",
            wraplength=240,
        )
        self.media_status.pack(anchor="w", padx=16, pady=(0, 10))
        self.video_combo = ttk.Combobox(inspector, state="readonly")
        self.video_combo.pack(fill="x", padx=14, pady=(0, 10))
        self.video_combo.set("Avval media indeksini tanlang")
        self.render_button = ttk.Button(
            inspector,
            text="?  Sinov videosini yaratish",
            style="Accent.TButton",
            command=self.render_preview,
        )
        self.render_button.pack(fill="x", padx=14, pady=(2, 7))
        self.open_button = ttk.Button(inspector, text="Videoni ko?rish", command=self.open_preview)
        self.open_button.pack(fill="x", padx=14)
        self.auto_button = ttk.Button(
            inspector,
            text="AI Auto Montajni yaratish",
            style="Accent.TButton",
            command=self.start_auto_montage,
        )
        self.auto_button.pack(fill="x", padx=14, pady=(12, 5))
        self.ai_core_button = ttk.Button(
            inspector,
            text="AI Core: Sinxron multicamera timeline",
            command=self.start_ai_core_montage,
        )
        self.ai_core_button.pack(fill="x", padx=14, pady=(0, 7))
        self.render_job_button = ttk.Button(
            inspector,
            text="Yakuniy videoni render qilish",
            command=self.start_render_job,
            state="disabled",
        )
        self.render_job_button.pack(fill="x", padx=14, pady=(0, 7))
        self.render_progress = ttk.Progressbar(
            inspector,
            variable=self.render_progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.render_progress.pack(fill="x", padx=14, pady=(0, 8))
        self.bridge_button = ttk.Button(
            inspector, text="Premiere Bridge'ni yoqish", command=self.start_premiere_bridge
        )
        self.bridge_button.pack(fill="x", padx=14, pady=(0, 5))
        self.send_premiere_button = ttk.Button(
            inspector,
            text="AI cut XML'ni Premiere'ga uzatish",
            command=self.send_to_premiere,
            state="disabled",
        )
        self.send_premiere_button.pack(fill="x", padx=14, pady=(0, 5))
        self.send_source_premiere_button = ttk.Button(
            inspector,
            text="Multicam source XML'ni uzatish",
            command=self.send_source_to_premiere,
            state="disabled",
        )
        self.send_source_premiere_button.pack(fill="x", padx=14, pady=(0, 5))
        self.preview_status = tk.Label(
            inspector,
            text="Eksport hali bajarilmagan.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 8),
            justify="left",
            wraplength=240,
        )
        self.preview_status.pack(anchor="w", padx=16, pady=(10, 14))
        tk.Frame(inspector, bg=border, height=1).pack(fill="x", padx=14, pady=5)
        tk.Label(
            inspector, text="DIAGNOSTIKA", bg=surface, fg=text, font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", padx=16, pady=(8, 6))
        ttk.Button(inspector, text="Tizimni tekshirish", command=self.diagnose).pack(
            fill="x", padx=14, pady=(0, 8)
        )
        self.diag = tk.Text(
            inspector,
            height=7,
            bg="#0d1423",
            fg="#cbd8ed",
            insertbackground=text,
            relief="flat",
            font=("Consolas", 8),
            wrap="word",
            padx=10,
            pady=8,
            highlightthickness=1,
            highlightbackground=border,
        )
        self.diag.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.diag.insert(
            "1.0",
            "Lokal konfiguratsiya yuklandi.\n"
            "Asl media avtomatik ochilmadi.\n"
            "Diagnostika tugmasini bosing.",
        )
        self.diag.configure(state="disabled")

        footer = tk.Frame(outer, bg=bg)
        footer.pack(fill="x", pady=(12, 0))
        tk.Label(
            footer, text="?  ASL MEDIA: FAQAT O?QISH", bg=bg, fg=good, font=("Segoe UI", 8, "bold")
        ).pack(side="left")
        tk.Label(
            footer, text=f"NATIJA: {self.policy.output_root}", bg=bg, fg=muted, font=("Segoe UI", 8)
        ).pack(side="right")

    def refresh_projects(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.projects.clear()
        for folder, payload in _project_rows(self.policy):
            project_id = str(payload.get("project_id", folder.name))
            self.projects[project_id] = (folder, payload)
            created = str(payload.get("created_at", ""))[:16].replace("T", " ")
            self.tree.insert(
                "",
                "end",
                iid=project_id,
                text=str(payload.get("title", folder.name)),
                values=(created, payload.get("status", "new")),
            )

    def create_dialog(self) -> None:
        dialog = tk.Toplevel(self.root)
        dialog.title("Yangi AI Editor loyihasi")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Yangi loyiha nomi", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Loyiha nomini kiriting", style="Muted.TLabel").pack(
            anchor="w", pady=(4, 8)
        )
        entry = ttk.Entry(frame, width=46)
        entry.pack(fill="x", pady=(0, 14))
        entry.focus_set()

        ttk.Label(frame, text="Ijodiy yo'nalish va montaj profili", style="PanelTitle.TLabel").pack(
            anchor="w"
        )
        profile_by_label: dict[str, CreativeProfile] = {}
        for profile in self.profile_catalog.profiles.values():
            label = f"{profile.name}  |  {profile.project_type}"
            profile_by_label[label] = profile
        profile_labels = tuple(profile_by_label)
        default_profile = self.profile_catalog.get(self.profile_catalog.default_profile)
        default_label = next(
            label
            for label, profile in profile_by_label.items()
            if profile.profile_id == default_profile.profile_id
        )
        profile_choice = tk.StringVar(value=default_label)
        profile_combo = ttk.Combobox(
            frame,
            textvariable=profile_choice,
            values=profile_labels,
            state="readonly",
            width=43,
        )
        profile_combo.pack(fill="x", pady=(7, 7))
        description = tk.StringVar(value=default_profile.description)
        ttk.Label(frame, textvariable=description, style="Muted.TLabel", wraplength=360).pack(
            anchor="w", pady=(0, 14)
        )

        def update_description(_event: object = None) -> None:
            selected = profile_by_label.get(profile_choice.get())
            if selected is not None:
                description.set(selected.description)

        profile_combo.bind("<<ComboboxSelected>>", update_description)

        def save() -> None:
            selected_profile = profile_by_label.get(profile_choice.get())
            if selected_profile is None:
                messagebox.showerror(
                    "Profil tanlanmagan", "Ijodiy profilni tanlang.", parent=dialog
                )
                return
            try:
                folder, payload = create_project(
                    self.config,
                    entry.get(),
                    project_type=selected_profile.project_type,
                    profile_id=selected_profile.profile_id,
                )
            except (ValueError, OSError, WeddingEditorError) as exc:
                messagebox.showerror("Loyiha yaratilmadi", str(exc), parent=dialog)
                return
            self.active_profile_id = selected_profile.profile_id
            dialog.destroy()
            self.refresh_projects()
            self.tree.selection_set(payload["project_id"])
            self.active.configure(
                text=(
                    f"Faol loyiha: {payload['title']}\nProfil: {payload['profile_name']}\n{folder}"
                )
            )
            messagebox.showinfo("Tayyor", f"Loyiha yaratildi:\n{folder}", parent=self.root)

        row = ttk.Frame(frame, style="Panel.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="Bekor qilish", command=dialog.destroy).pack(side="right")
        ttk.Button(row, text="Yaratish", command=save).pack(side="right", padx=(0, 8))
        entry.bind("<Return>", lambda _event: save())
        dialog.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dialog.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{max(0, x)}+{max(0, y)}")

    def open_project(self) -> None:
        selected = self.tree.selection()
        if not selected or selected[0] not in self.projects:
            messagebox.showwarning(
                "Loyiha tanlanmagan", "Avval ro'yxatdan loyihani tanlang.", parent=self.root
            )
            return
        folder, payload = self.projects[selected[0]]
        metadata = folder / "project.json"
        self.policy.assert_readable(metadata)
        if self.policy.role_of(metadata) is None:
            messagebox.showerror(
                "Ruxsat yo'q", "Loyiha output papkasi ichida bo'lishi kerak.", parent=self.root
            )
            return
        project_type = str(payload.get("project_type", "wedding"))
        stored_profile_id = str(payload.get("profile_id", ""))
        try:
            profile = (
                self.profile_catalog.get(stored_profile_id)
                if stored_profile_id
                else self.profile_catalog.default_for(project_type)
            )
        except CreativeProfileError as exc:
            messagebox.showerror("Loyiha profili topilmadi", str(exc), parent=self.root)
            return
        self.active_profile_id = profile.profile_id
        self.active.configure(
            text=(
                f"Faol loyiha: {payload.get('title', folder.name)}\\n"
                f"Profil: {profile.name}\\n{folder}"
            )
        )
        messagebox.showinfo(
            "Loyiha ochildi",
            f"Metadata o'qildi. Media fayllar ochilmadi.\n{folder}",
            parent=self.root,
        )

    def select_media_index(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Media indeksini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("Media index JSON", "*.json")],
        )
        if not selected:
            return
        try:
            index_path = Path(selected)
            summary = summarize_media_index(index_path, self.policy)
            payload = _read_media_index(index_path, self.policy)
        except (OSError, ValueError, WeddingEditorError) as exc:
            messagebox.showerror("Media indeksi o'qilmadi", str(exc), parent=self.root)
            return

        files = payload["files"]
        assert isinstance(files, list)
        choices = build_video_choices(files)

        self.media_index_path = index_path
        self.render_job_manifest_path = None
        self.render_job_button.configure(state="disabled")
        self.auto_xml_path = None
        self.source_xml_path = None
        self.send_premiere_button.configure(state="disabled")
        self.send_source_premiere_button.configure(state="disabled")
        self.video_choice_by_label = choices
        self.video_combo.configure(values=list(choices))
        if choices:
            self.video_combo.current(0)
        else:
            self.video_combo.set("Indeksda video klip topilmadi")
        self.preview_path = None
        self.preview_status.configure(text="Eksport hali bajarilmagan.")
        duration = int(summary["video_duration_seconds"])
        hours, remainder = divmod(duration, 3600)
        minutes, seconds = divmod(remainder, 60)
        self.media_status.configure(
            text=(
                f"Indeks ko'rildi: {summary['total']} yozuv | "
                f"{summary['videos']} video | {summary['photos']} rasm | "
                f"{summary['audio']} audio"
            )
        )
        messagebox.showinfo(
            "Media indeksi tayyor",
            f"Video davomiyligi: {hours:02d}:{minutes:02d}:{seconds:02d}\n"
            f"Tanlash mumkin bo'lgan video: {len(choices)} ta.\n"
            "Hozircha media fayllari ochilmadi.",
            parent=self.root,
        )

    def start_auto_montage(self) -> None:
        if self.auto_running or self.rendering:
            return
        if self.media_index_path is None:
            self.preview_status.configure(text="Avval media indeksini tanlang.")
            return
        try:
            payload = _read_media_index(self.media_index_path, self.policy)
            files = payload["files"]
            assert isinstance(files, list)
            video_count = count_video_records(files)
        except (OSError, ValueError, WeddingEditorError) as exc:
            self.preview_status.configure(text=f"Indeks xatosi: {exc}")
            return
        if video_count < 1:
            self.preview_status.configure(text="Indeksda video topilmadi.")
            return
        approved = messagebox.askyesno(
            "AI Auto Montaj",
            f"{video_count} ta videoni lokal tahlil qilishga ruxsat berasizmi?\n\n"
            "Asl fayllar faqat o'qiladi. Barcha natijalar output papkasiga yoziladi. "
            "Premiere loyihasi hozircha o'zgartirilmaydi.",
            parent=self.root,
        )
        if not approved:
            return
        self.render_job_manifest_path = None
        self.render_job_button.configure(state="disabled")
        self.auto_xml_path = None
        self.source_xml_path = None
        self.send_premiere_button.configure(state="disabled")
        self.send_source_premiere_button.configure(state="disabled")
        self.auto_running = True
        self.auto_button.configure(state="disabled")
        self.ai_core_button.configure(state="disabled")
        self.preview_status.configure(
            text=f"AI tahlil boshlandi: {video_count} ta video. Jarayon fonda ishlaydi..."
        )
        self.auto_thread = threading.Thread(
            target=self._auto_worker,
            args=(
                self.media_index_path,
                self.config,
                self.policy,
                self.active_profile_id,
                self.auto_results,
            ),
            name="ai-editor-auto-montage",
            daemon=False,
        )
        self.auto_thread.start()
        self.root.after(200, self._poll_auto_result)

    @staticmethod
    def _auto_worker(
        index_path: Path,
        config: AppConfig,
        policy: ProtectionPolicy,
        profile_id: str,
        results: queue.Queue[tuple[bool, dict[str, object] | Exception]],
    ) -> None:
        run_auto_worker(
            index_path,
            config,
            policy,
            profile_id,
            results,
            pipeline=run_auto_pipeline,
        )

    def _poll_auto_result(self) -> None:
        try:
            succeeded, result = self.auto_results.get_nowait()
        except queue.Empty:
            self.root.after(250, self._poll_auto_result)
            return
        self.auto_running = False
        self.auto_thread = None
        self.auto_button.configure(state="normal")
        self.ai_core_button.configure(state="normal")
        if not succeeded:
            self.preview_status.configure(text=f"AI montaj tayyorlanmadi: {result}")
            return
        assert isinstance(result, dict)
        self.auto_xml_path = Path(str(result["premiere_xml"]))
        self.send_premiere_button.configure(state="normal")
        render_info = result.get("render_job")
        render_status = "RenderJob tayyor emas"
        if isinstance(render_info, dict) and render_info.get("ready") is True:
            manifest_value = render_info.get("manifest")
            if isinstance(manifest_value, str) and manifest_value:
                manifest = Path(manifest_value)
                if (
                    not manifest.is_symlink()
                    and manifest.is_file()
                    and self.policy.role_of(manifest.resolve(strict=True)) is PathRole.OUTPUT
                ):
                    self.render_job_manifest_path = manifest.resolve(strict=True)
                    self.render_job_button.configure(state="normal")
                    render_status = "RenderJob tayyor"
                else:
                    render_status = "RenderJob manifesti topilmadi yoki himoyalanmagan"
        elif isinstance(render_info, dict):
            blockers = render_info.get("blockers", [])
            render_status = "RenderJob bloklandi: " + ", ".join(str(item) for item in blockers)
        self.preview_status.configure(
            text=(
                f"AI TAHLIL TAYYOR | {result['source_files']} video | "
                f"{result['shots']} sahna | {result['selected_shots']} tanlandi | "
                f"{result['duration_seconds']:.1f} soniya\n"
                f"Audio sync: {result['sync_status']} | Musiqa: "
                f"{'bor' if result['music_included'] else 'topilmadi'}\n"
                f"{render_status}\nPremiere XML: {self.auto_xml_path}"
            )
        )

    def start_ai_core_montage(self) -> None:
        if self.auto_running or self.rendering:
            return
        if self.media_index_path is None:
            self.preview_status.configure(text="Avval media indeksini tanlang.")
            return
        try:
            payload = _read_media_index(self.media_index_path, self.policy)
            source_root = Path(str(payload["source_root"])).resolve(strict=True)
            files = payload["files"]
            assert isinstance(files, list)
            video_count = count_video_records(files)
        except (OSError, KeyError, TypeError, ValueError, WeddingEditorError) as exc:
            self.preview_status.configure(text=f"AI Core indeks xatosi: {exc}")
            return
        if video_count < 1:
            self.preview_status.configure(text="Indeksda video topilmadi.")
            return
        approved = messagebox.askyesno(
            "Studio AI Core 1.1",
            f"{video_count} ta videodan AI Core camera-angle tanlovi va sinxron source "
            "timeline yaratishiga ruxsat berasizmi?\n\n"
            "AI cut vizual sifat bahosi bilan kamera tanlaydi; mos sinxron original "
            "kamera audiosi cut'ga bog'lanadi. Musiqa tanlash va audio miks hali qo'lda. "
            "Natijalar yangi "
            "output papkasiga yoziladi. Original videolar va Premiere loyihasi "
            "o'zgartirilmaydi. Import har bir XML uchun alohida tasdiqlanadi.",
            parent=self.root,
        )
        if not approved:
            return

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        writer: SafeWriter | None = None
        for suffix in range(1, 6):
            tail = "" if suffix == 1 else f"-{suffix}"
            candidate = SafeWriter(self.policy.output_root / f"ai-core-{stamp}{tail}")
            try:
                candidate.ensure_root(fresh=True)
            except FileExistsError:
                continue
            writer = candidate
            break
        if writer is None:
            self.preview_status.configure(text="AI Core output papkasini yaratib bo'lmadi.")
            return

        self.ai_core_writer = writer
        self.render_job_manifest_path = None
        self.render_job_button.configure(state="disabled")
        self.auto_xml_path = None
        self.source_xml_path = None
        self.send_premiere_button.configure(state="disabled")
        self.send_source_premiere_button.configure(state="disabled")
        self.auto_running = True
        self.auto_button.configure(state="disabled")
        self.ai_core_button.configure(state="disabled")
        self.preview_status.configure(
            text=(
                f"AI Core boshlandi: {video_count} ta video. "
                "Sinxronlash va timeline tayyorlanmoqda..."
            )
        )
        self.ai_core_thread = threading.Thread(
            target=self._ai_core_worker,
            args=(
                self.media_index_path,
                source_root,
                self.config,
                self.policy,
                self.active_profile_id,
                writer,
                self.ai_core_results,
            ),
            name="studio-ai-core-montage",
            daemon=False,
        )
        self.ai_core_thread.start()
        self.root.after(200, self._poll_ai_core_result)

    @staticmethod
    def _ai_core_worker(
        index_path: Path,
        source_root: Path,
        config: AppConfig,
        policy: ProtectionPolicy,
        profile_id: str,
        writer: SafeWriter,
        results: queue.Queue[tuple[str, object]],
    ) -> None:
        checkpoints = []
        try:
            request = JobRequest(
                source_root=source_root,
                output_root=writer.root,
                profile_id=profile_id,
            )
            result = run_profile_job(
                request,
                config=config,
                index_path=index_path,
                policy=policy,
                writer=writer,
                checkpoint_callback=checkpoints.append,
                progress_callback=lambda module_id, current, total, state: results.put(
                    ("progress", f"{current}/{total} | {module_id} | {state.value}")
                ),
            )
            if checkpoints:
                writer.write_json(
                    "checkpoint.json",
                    checkpoints[-1].model_dump(mode="json"),
                )
            premiere_xml_ref = next(
                (
                    reference
                    for stage in result.stage_results
                    if stage.module_id == "editing_engine"
                    for reference in stage.output_refs
                    if reference.startswith("premiere/") and reference.endswith(".xml")
                ),
                None,
            )
            premiere_xml = writer.path(premiere_xml_ref) if premiere_xml_ref else None
            inspection_path = writer.path("quality_inspection.json")
            inspection = (
                json.loads(inspection_path.read_text(encoding="utf-8"))
                if inspection_path.is_file()
                else {}
            )
            source_xml_ref = inspection.get("source_timeline_xml")
            source_xml_path = (
                writer.path(source_xml_ref)
                if isinstance(source_xml_ref, str)
                else None
            )
            report = {
                "schema": "studio-ai-core-gui-run/1",
                "job_id": str(result.job_id),
                "state": result.state.value,
                "profile_id": profile_id,
                "stages": [
                    stage.model_dump(mode="json") for stage in result.stage_results
                ],
                "premiere_xml": (
                    str(premiere_xml)
                    if premiere_xml is not None and premiere_xml.is_file()
                    else None
                ),
                "timeline_mode": inspection.get("timeline_mode", "unknown"),
                "source_timeline_xml": (
                    str(source_xml_path)
                    if source_xml_path is not None and source_xml_path.is_file()
                    else None
                ),
                "multicamera_source_timeline_exported": inspection.get(
                    "multicamera_source_timeline_exported", False
                ),
                "ai_edit_cut_applied": inspection.get("ai_edit_cut_applied", False),
                "camera_angle_selection_method": inspection.get(
                    "camera_angle_selection_method", "sequential_edl"
                ),
                "camera_angle_switch_count": inspection.get("camera_angle_switch_count", 0),
                "ai_edit_audio_included": inspection.get("ai_edit_audio_included", False),
                "ai_edit_audio_clip_count": inspection.get("ai_edit_audio_clip_count", 0),
                "ai_edit_audio_coverage_ratio": inspection.get(
                    "ai_edit_audio_coverage_ratio", 0.0
                ),
                "human_review_required": True,
                "premiere_import_applied": False,
                "source_media_modified": False,
                "premiere_project_modified": False,
            }
            writer.write_json("ai_core_report.json", report)
            if result.state.value != "ready_for_review" or premiere_xml is None:
                details = "; ".join(
                    warning
                    for stage in result.stage_results
                    for warning in stage.warnings
                )
                raise RuntimeError(
                    f"AI Core {result.state.value}. {details or 'Timeline XML not created.'}"
                )
            if not premiere_xml.is_file():
                raise RuntimeError("AI Core Premiere XML output is missing.")
            results.put(
                (
                    "complete",
                    {
                        "premiere_xml": str(premiere_xml),
                        "source_timeline_xml": (
                            str(source_xml_path)
                            if source_xml_path is not None and source_xml_path.is_file()
                            else None
                        ),
                        "timeline_mode": inspection.get("timeline_mode", "unknown"),
                        "multicamera_source_timeline_exported": inspection.get(
                            "multicamera_source_timeline_exported", False
                        ),
                        "ai_edit_cut_applied": inspection.get("ai_edit_cut_applied", False),
                        "camera_angle_selection_method": inspection.get(
                            "camera_angle_selection_method", "sequential_edl"
                        ),
                        "camera_angle_switch_count": inspection.get("camera_angle_switch_count", 0),
                        "ai_edit_audio_included": inspection.get("ai_edit_audio_included", False),
                        "ai_edit_audio_clip_count": inspection.get("ai_edit_audio_clip_count", 0),
                        "ai_edit_audio_coverage_ratio": inspection.get(
                            "ai_edit_audio_coverage_ratio", 0.0
                        ),
                        "sync_status": inspection.get("sync_status", "unknown"),
                        "output_root": str(writer.root),
                    },
                )
            )
        except Exception as exc:
            results.put(("failed", exc))

    def _poll_ai_core_result(self) -> None:
        try:
            event, payload = self.ai_core_results.get_nowait()
        except queue.Empty:
            self.root.after(250, self._poll_ai_core_result)
            return
        if event == "progress":
            self.preview_status.configure(text=f"AI Core: {payload}")
            self.root.after(200, self._poll_ai_core_result)
            return
        self.auto_running = False
        self.ai_core_thread = None
        self.auto_button.configure(state="normal")
        self.ai_core_button.configure(state="normal")
        if event == "failed":
            self.preview_status.configure(text=f"AI Core bajarilmadi: {payload}")
            return
        if not isinstance(payload, dict):
            self.preview_status.configure(text="AI Core natijasi noto'g'ri formatda.")
            return
        self.auto_xml_path = Path(str(payload["premiere_xml"]))
        source_xml_value = payload.get("source_timeline_xml")
        self.source_xml_path = (
            Path(str(source_xml_value)) if isinstance(source_xml_value, str) else None
        )
        if (
            not self.auto_xml_path.is_file()
            or self.policy.role_of(self.auto_xml_path.resolve(strict=True)) is not PathRole.OUTPUT
        ):
            self.auto_xml_path = None
            self.preview_status.configure(text="AI Core XML output himoya tekshiruvidan o'tmadi.")
            return
        self.send_premiere_button.configure(state="normal")
        if (
            self.source_xml_path is not None
            and self.source_xml_path.is_file()
            and self.policy.role_of(self.source_xml_path.resolve(strict=True)) is PathRole.OUTPUT
        ):
            self.send_source_premiere_button.configure(state="normal")
        camera_cut_label = (
            "ha" if payload["ai_edit_cut_applied"] else "hali yo'q"
        )
        audio_label = (
            "bor" if payload["ai_edit_audio_included"] else "mavjud emas"
        )
        self.preview_status.configure(
            text=(
                "AI CORE TIMELINE TAYYOR | "
                f"Sync: {payload['sync_status']} | "
                f"Mode: {payload['timeline_mode']}\n"
                f"AI final camera cut: {camera_cut_label}\n"
                f"Angle selection: {payload['camera_angle_selection_method']} | "
                f"switches: {payload['camera_angle_switch_count']}\n"
                f"Original audio: {'bor' if payload['ai_edit_audio_included'] else 'yo\'q'} | "
                f"coverage: {payload['ai_edit_audio_coverage_ratio']:.0%}\n"
                f"Premiere XML: {self.auto_xml_path}\n"
                f"Source XML: {self.source_xml_path or 'mavjud emas'}\n"
                "Kerakli XML'ni Premiere'ga uzating; import CEP panelida tasdiqlanadi."
            )
        )

    def start_render_job(self) -> None:
        if self.rendering or self.auto_running:
            return
        if self.render_job_manifest_path is None:
            self.preview_status.configure(
                text="Avval AI Auto Montajni yaratib, RenderJob tayyorlang."
            )
            return
        try:
            job = load_render_job_manifest(self.render_job_manifest_path, self.policy)
        except (OSError, ValueError, PermissionError, FileExistsError, WeddingEditorError) as exc:
            self.render_job_button.configure(state="disabled")
            self.preview_status.configure(text=f"RenderJob tekshiruvi muvaffaqiyatsiz: {exc}")
            return
        duration = job.plan.total_frames * job.plan.sequence_fps_den / job.plan.sequence_fps_num
        audio_count = len(job.plan.audio_inputs)
        approved = messagebox.askyesno(
            "Yakuniy video renderi",
            f"Davomiylik: {duration:.1f} soniya\n"
            f"Audio manbalari: {audio_count} ta\n"
            f"Natija: {job.output_path}\n\n"
            "FFmpeg lokal kompyuterda ishga tushadi. Asl video va audio fayllar "
            "faqat o?qiladi. Mavjud fayl ustidan yozilmaydi. Renderni boshlaysizmi?",
            parent=self.root,
        )
        if not approved:
            return

        self.active_render_job = job
        self.rendering = True
        self.render_progress_var.set(0.0)
        self.render_button.configure(state="disabled")
        self.render_job_button.configure(state="disabled")
        self.auto_button.configure(state="disabled")
        self.ai_core_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.video_combo.configure(state="disabled")
        self.root.configure(cursor="watch")
        self.preview_status.configure(
            text=(
                "Yakuniy render boshlandi. Progress tekshiruvdan o?tgan "
                "kadrlar bo?yicha ko?rsatiladi..."
            )
        )
        self.render_job_thread = threading.Thread(
            target=self._render_job_worker,
            args=(job, self.policy, self.render_job_events),
            name="ai-editor-final-render",
            daemon=False,
        )
        self.render_job_thread.start()
        self.root.after(100, self._poll_render_job_result)

    @staticmethod
    def _render_job_worker(
        job: RenderJob,
        policy: ProtectionPolicy,
        events: queue.Queue[RenderJobEvent],
    ) -> None:
        run_render_job_worker(job, policy, events)

    def _finish_render_job(self) -> None:
        self.rendering = False
        self.render_job_thread = None
        self.root.configure(cursor="")
        self.render_button.configure(state="normal")
        self.auto_button.configure(state="normal")
        self.ai_core_button.configure(state="normal")
        self.video_combo.configure(state="readonly")
        self.open_button.configure(state="normal" if self.preview_path is not None else "disabled")
        if self.active_render_job is not None:
            output = Path(self.active_render_job.output_path)
            if not output.exists() and not output.is_symlink():
                self.render_job_button.configure(state="normal")
        self.active_render_job = None

    def _poll_render_job_result(self) -> None:
        while True:
            try:
                event, payload = self.render_job_events.get_nowait()
            except queue.Empty:
                if self.rendering:
                    self.root.after(150, self._poll_render_job_result)
                return
            if event == "progress":
                if isinstance(payload, RenderProgress):
                    percent = payload.percent if payload.percent is not None else 0.0
                    self.render_progress_var.set(percent)
                    frame_text = f" | {payload.frame} kadr" if payload.frame is not None else ""
                    self.preview_status.configure(
                        text=f"Yakuniy render: {percent:.1f}%{frame_text}"
                    )
                continue
            if event == "completed" and isinstance(payload, RenderExecutionResult):
                self._finish_render_job()
                self.preview_path = payload.output_path
                self.render_progress_var.set(100.0)
                self.render_job_button.configure(state="disabled")
                self.open_button.configure(state="normal")
                self.preview_status.configure(
                    text=(
                        f"YAKUNIY VIDEO TAYYOR | {payload.frame_count} kadr | "
                        f"{payload.duration_seconds:.1f} soniya\n"
                        f"Audio QC: PASS | SHA-256: {payload.output_sha256[:16]}...\n"
                        f"{payload.output_path}"
                    )
                )
                return
            if event == "failed" and isinstance(payload, Exception):
                self._finish_render_job()
                self.preview_status.configure(text=f"Yakuniy render bajarilmadi: {payload}")
                return

    def start_premiere_bridge(self) -> None:
        if self.premiere_bridge is not None:
            self.preview_status.configure(text="Premiere Bridge allaqachon ishlayapti.")
            return
        try:
            bridge = PremiereBridge(self.policy.output_root)
            host, port = bridge.start()
        except (OSError, ValueError) as exc:
            self.preview_status.configure(text=f"Bridge ishga tushmadi: {exc}")
            return
        self.premiere_bridge = bridge
        self.preview_status.configure(
            text=f"Bridge ishlayapti: http://{host}:{port}\nToken: {bridge.token}\n"
            "Premiere panelida tokenni kiriting."
        )
        self.bridge_button.configure(state="disabled")

    def send_to_premiere(self) -> None:
        if self.premiere_bridge is None:
            self.preview_status.configure(text="Avval Premiere Bridge'ni yoqing.")
            return
        if self.auto_xml_path is None or not self.auto_xml_path.is_file():
            self.preview_status.configure(text="Premiere XML topilmadi. Avval AI montaj yarating.")
            return
        try:
            command = self.premiere_bridge.enqueue_import_xml(str(self.auto_xml_path))
        except (OSError, ValueError) as exc:
            self.preview_status.configure(text=f"XML uzatilmadi: {exc}")
            return
        self.preview_status.configure(
            text=f"XML Premiere paneliga yuborildi.\nBuyruq: {command['id']}\n"
            "Import faqat Premiere panelidagi tasdiq tugmasi bosilganda bajariladi."
        )

    def send_source_to_premiere(self) -> None:
        if self.premiere_bridge is None:
            self.preview_status.configure(text="Avval Premiere Bridge'ni yoqing.")
            return
        if self.source_xml_path is None or not self.source_xml_path.is_file():
            self.preview_status.configure(text="Multicam source XML topilmadi.")
            return
        try:
            command = self.premiere_bridge.enqueue_import_xml(str(self.source_xml_path))
        except (OSError, ValueError) as exc:
            self.preview_status.configure(text=f"Source XML uzatilmadi: {exc}")
            return
        self.preview_status.configure(
            text=f"Multicam source XML Premiere paneliga yuborildi.\nBuyruq: {command['id']}\n"
            "Import faqat Premiere panelidagi tasdiq tugmasi bosilganda bajariladi."
        )

    def render_preview(self) -> None:
        if self.rendering:
            return
        if self.media_index_path is None:
            self.preview_status.configure(text="Avval media indeksini tanlang.")
            return
        label = self.video_combo.get()
        record = self.video_choice_by_label.get(label)
        if record is None:
            self.preview_status.configure(text="Klip tanlanmagan. Ro'yxatdan bitta video tanlang.")
            return

        self.rendering = True
        self.render_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.video_combo.configure(state="disabled")
        self.root.configure(cursor="watch")
        self.preview_status.configure(
            text="Eksport boshlandi. Jarayon tugaguncha shu oynada holat ko'rsatiladi..."
        )
        self.render_thread = threading.Thread(
            target=self._render_worker,
            args=(
                self.media_index_path,
                str(record.get("id", "")),
                self.config,
                self.policy,
                self.render_results,
            ),
            name="wedding-preview-render",
            daemon=False,
        )
        self.render_thread.start()
        self.root.after(100, self._poll_render_result)

    @staticmethod
    def _render_worker(
        index_path: Path,
        media_id: str,
        config: AppConfig,
        policy: ProtectionPolicy,
        results: queue.Queue[tuple[bool, Path | Exception]],
    ) -> None:
        run_render_worker(
            index_path,
            media_id,
            config,
            policy,
            results,
            renderer=render_single_clip_preview,
        )

    def _poll_render_result(self) -> None:
        try:
            succeeded, result = self.render_results.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_render_result)
            return

        self.rendering = False
        self.render_thread = None
        self.root.configure(cursor="")
        self.render_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.video_combo.configure(state="readonly")
        if not succeeded:
            self.preview_status.configure(text=f"Eksport bajarilmadi: {result}")
            return
        assert isinstance(result, Path)
        self.preview_path = result
        self.preview_status.configure(
            text=f"TAYYOR | MP4 tekshirildi | Asl klip SHA-256 o'zgarmagan\n{result}"
        )

    def on_close(self) -> None:
        if self.rendering or self.auto_running:
            messagebox.showwarning(
                "Jarayon davom etmoqda",
                "Eksport yoki AI montaj tugamaguncha dastur oynasini yoping demaymiz. "
                "Bu ishchi jarayonni xavfsiz yakunlash uchun kerak.",
                parent=self.root,
            )
            return
        if self.premiere_bridge is not None:
            self.premiere_bridge.stop()
            self.premiere_bridge = None
        self.root.destroy()

    def open_preview(self) -> None:
        if self.preview_path is None or not self.preview_path.is_file():
            messagebox.showwarning(
                "Video topilmadi", "Avval sinov videosini yarating.", parent=self.root
            )
            return
        if self.policy.role_of(self.preview_path.resolve(strict=True)) is not PathRole.OUTPUT:
            messagebox.showerror(
                "Himoya xatosi", "Video ruxsat etilgan output papkasida emas.", parent=self.root
            )
            return
        os.startfile(str(self.preview_path))

    def diagnose(self) -> None:
        self.diag.configure(state="normal")
        self.diag.delete("1.0", "end")
        self.diag.insert("end", "Tekshirilmoqda...\n")
        self.root.update_idletasks()
        try:
            checks: list[Check] = run_doctor(self.config)
        except Exception as exc:
            self.diag.insert("end", f"Diagnostika xatosi: {exc}\n")
            self.diag.configure(state="disabled")
            return
        for check in checks:
            mark = {"ok": "PASS", "warn": "WARN", "fail": "FAIL"}[check.status]
            self.diag.insert("end", f"[{mark}] {check.name}: {check.detail}\n")
        passed = sum(item.status == "ok" for item in checks)
        self.diag.insert("end", f"\nNatija: {passed}/{len(checks)} tekshiruv muvaffaqiyatli.")
        self.diag.configure(state="disabled")


def _show_splash(root: tk.Tk) -> None:
    """Show a short, local brand splash before the main editor window."""
    root.withdraw()
    splash = tk.Toplevel(root)
    splash.overrideredirect(True)
    splash.configure(bg="#080d18")
    width, height = 560, 320
    x = (splash.winfo_screenwidth() - width) // 2
    y = (splash.winfo_screenheight() - height) // 2
    splash.geometry(f"{width}x{height}+{x}+{y}")

    canvas = tk.Canvas(
        splash,
        width=width,
        height=height,
        bg="#080d18",
        highlightthickness=1,
        highlightbackground="#263957",
    )
    canvas.pack(fill="both", expand=True)
    canvas.create_rectangle(0, 0, 8, height, fill="#77a6ff", outline="")
    canvas.create_oval(330, 30, 620, 320, outline="#172c4c", width=2)
    canvas.create_oval(360, 60, 590, 290, outline="#24446c", width=2)
    canvas.create_oval(390, 90, 560, 260, outline="#426b9b", width=2)
    canvas.create_oval(420, 120, 530, 230, outline="#8bb7ed", width=3)
    canvas.create_oval(447, 147, 503, 203, outline="#d5e8ff", width=2)
    canvas.create_line(330, 250, 550, 30, fill="#25466f", width=2)
    canvas.create_line(365, 280, 560, 85, fill="#345f91", width=1)
    canvas.create_polygon(0, 255, 560, 175, 560, 320, 0, 320, fill="#0c1729", outline="")
    canvas.create_text(
        42, 92, anchor="w", text="AI EDITOR", fill="#f1f6ff", font=("Segoe UI", 29, "bold")
    )
    canvas.create_text(
        44,
        137,
        anchor="w",
        text="KARIMOV PRODUCTION",
        fill="#8db8f2",
        font=("Segoe UI", 11, "bold"),
    )
    canvas.create_line(44, 165, 250, 165, fill="#456b9a", width=2)
    canvas.create_text(
        44,
        190,
        anchor="w",
        text="CREATIVE WORKFLOW  /  LOCAL STUDIO",
        fill="#8296b5",
        font=("Segoe UI", 8, "bold"),
    )
    canvas.create_text(
        width - 22,
        height - 17,
        anchor="e",
        text="INITIALIZING",
        fill="#6f83a2",
        font=("Segoe UI", 7, "bold"),
    )

    def finish_splash() -> None:
        splash.destroy()
        root.deiconify()

    splash.after(2200, finish_splash)


def launch_gui(config_path: Path | None = None) -> None:
    config = load_config(config_path)
    if config.output_root is None:
        raise ConfigError("GUI uchun output_root sozlanishi kerak.")
    policy = build_policy(
        sources=config.source_roots,
        output_root=config.output_root,
        tools_dir=config.ffmpeg_dir if config.ffmpeg_dir.is_dir() else None,
    )
    install_runtime_audit_hook(policy)
    root = tk.Tk()
    WeddingEditorWindow(root, config, policy)
    _show_splash(root)
    root.mainloop()
