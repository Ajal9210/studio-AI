"""Lokal Tkinter GUI: loyiha papkalarini boshqarish va diagnostika.

A6 modullashtirishdan keyin bu modul **facade** hamdir: oyna, ishga tushirish
va eski public API qayta eksport qilinadi. Loyiha, media va worker logikasi
``gui_project``, ``gui_media`` va ``gui_workers`` modullariga ajratilgan.
"""

from __future__ import annotations

import contextlib
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import gui_media
from .analysis.edit_preservation import SequenceSnapshot
from .analysis.text_engine import SupportedLanguage
from .automation import run_auto_pipeline
from .core.config import AppConfig, load_config
from .core.creative_memory import HybridCreativeMemory, load_creative_memory
from .core.creative_profiles import (
    CreativeProfile,
    CreativeProfileCatalog,
    CreativeProfileError,
    load_profile_catalog,
)
from .core.errors import ConfigError, WeddingEditorError
from .core.pinned_tools import load_pinned_tools
from .core.policy import PathRole, ProtectionPolicy, build_policy
from .core.profile_translations import (
    LOCALE_LABELS,
    ProfileLocale,
    UI_DIALOG_COPY,
    localize_profile_fields,
)
from .core.runtime_guard import install_runtime_audit_hook, run_tool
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
from .gui_services import (
    activate_cloud_license_service,
    build_capabilities_summary,
    check_job_license_gate,
    clear_cloud_license_service,
    enqueue_and_run_render_service,
    format_license_summary,
    format_qc_summary,
    list_render_queue_summary,
    load_and_export_timeline_v3,
    load_snapshot_from_file_service,
    record_creative_feedback_service,
    resume_job_service,
    summarize_creative_memory_service,
)
from .licensing import DEFAULT_CLOUD_URL, LicenseVerificationError, evaluate_local_license, get_or_create_device_id
from .gui_theme import THEME, apply_studio_theme
from .gui_theme import show_splash as _show_splash
from .gui_workers import RenderJobEvent, run_auto_worker, run_render_job_worker, run_render_worker
from .premiere_bridge import PremiereBridge, default_bridge_dir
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
        self.auto_thread: threading.Thread | None = None
        self.subtitle_language_var = tk.StringVar(master=root, value="uz")
        self.transcript_path: Path | None = None
        self.premiere_bridge: PremiereBridge | None = None
        self.user_sequence_snapshot: SequenceSnapshot | None = None
        self.profile_locale: ProfileLocale = "uz"
        self.profile_buttons: dict[str, ttk.Button] = {}
        self.profile_detail_label: tk.Label | None = None
        self.stage_frames: dict[str, tk.Frame] = {}
        self.nav_buttons: dict[str, ttk.Button] = {}
        self.active_stage = "projects"
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.title("Studio AI — Karimov Production")
        root.geometry("1180x760")
        root.minsize(960, 640)
        self._build()
        self._refresh_license_badge()
        self._refresh_profile_cards()
        self.refresh_projects()

    def _switch_stage(self, stage_id: str) -> None:
        if stage_id not in self.stage_frames:
            return
        self.active_stage = stage_id
        self.stage_frames[stage_id].tkraise()
        for key, btn in self.nav_buttons.items():
            btn.configure(style="NavActive.TButton" if key == stage_id else "Nav.TButton")

    def _set_profile_locale(self, loc: ProfileLocale) -> None:
        self.profile_locale = loc
        self._refresh_profile_cards()

    def _select_profile(self, profile_id: str) -> None:
        self.active_profile_id = profile_id
        self._refresh_profile_cards()
        profile = self.profile_catalog.get(profile_id)
        loc_name, _, _ = localize_profile_fields(
            profile.profile_id,
            profile.name,
            profile.project_type,
            profile.description,
            self.profile_locale,
        )
        self.preview_status.configure(text=f"Faol AI profil tanlandi: {loc_name}")

    def _refresh_profile_cards(self) -> None:
        loc: ProfileLocale = getattr(self, "profile_locale", "uz")
        for profile_id, btn in self.profile_buttons.items():
            profile = self.profile_catalog.profiles.get(profile_id)
            if profile is None:
                continue
            loc_name, _, _ = localize_profile_fields(
                profile.profile_id,
                profile.name,
                profile.project_type,
                profile.description,
                loc,
            )
            btn.configure(
                text=loc_name,
                style="Accent.TButton" if profile_id == self.active_profile_id else "TButton",
            )
        if self.profile_detail_label is not None:
            active_prof = self.profile_catalog.profiles.get(self.active_profile_id)
            if active_prof is not None:
                loc_name, loc_type, loc_desc = localize_profile_fields(
                    active_prof.profile_id,
                    active_prof.name,
                    active_prof.project_type,
                    active_prof.description,
                    loc,
                )
                self.profile_detail_label.configure(
                    text=(
                        f"{loc_name}  |  {loc_type}\n"
                        f"{loc_desc}\n"
                        f"Kadr tezligi: {active_prof.target_fps} FPS · "
                        f"Klip davomiyligi: {active_prof.min_clip_seconds:.1f}–{active_prof.max_clip_seconds:.1f}s"
                    )
                )

    def _build(self) -> None:
        bg = THEME["bg"]
        surface = THEME["surface"]
        surface_2 = THEME["surface_2"]
        border = THEME["border"]
        text = THEME["text"]
        muted = THEME["muted"]
        accent = THEME["accent"]
        good = THEME["good"]
        apply_studio_theme(self.root)

        outer = tk.Frame(self.root, bg=bg)
        outer.pack(fill="both", expand=True, padx=22, pady=18)

        header = tk.Frame(outer, bg=bg)
        header.pack(fill="x", pady=(0, 16))
        brand = tk.Frame(header, bg=bg)
        brand.pack(side="left", fill="x", expand=True)
        tk.Label(brand, text="STUDIO AI", bg=bg, fg=accent, font=("Segoe UI", 9, "bold")).pack(
            anchor="w"
        )
        tk.Label(
            brand,
            text="Intellektual montaj ish maydoni",
            bg=bg,
            fg=text,
            font=("Segoe UI", 21, "bold"),
        ).pack(anchor="w", pady=(2, 0))
        tk.Label(
            brand,
            text="Loyihalar, 8 ta AI profil va Premiere eksporti — barchasi mahalliy kompyuteringizda.",
            bg=bg,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))

        status = tk.Frame(header, bg="#112b24", highlightthickness=1, highlightbackground="#1f5446")
        status.pack(side="right", anchor="center", padx=(12, 0), pady=6)
        self.license_badge_frame = status
        self.license_badge_label = tk.Label(
            status,
            text="MAHALLIY REJIM",
            bg="#112b24",
            fg=good,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=9,
            cursor="hand2",
        )
        self.license_badge_label.pack()
        self.license_badge_label.bind("<Button-1>", lambda _e: self.show_account_and_capabilities())

        content = tk.Frame(outer, bg=bg)
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=0, minsize=210)
        content.grid_columnconfigure(1, weight=1, minsize=460)
        content.grid_columnconfigure(2, weight=0, minsize=310)
        content.grid_rowconfigure(0, weight=1)

        # Column 0: Left Navigation Rail
        sidebar = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        sidebar.pack_propagate(False)
        tk.Label(
            sidebar, text="ISH MAYDONI", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(18, 8))

        self.nav_buttons = {}
        for stage_id, label in (
            ("projects", "Loyihalar"),
            ("montage", "AI Montaj (8 profil)"),
            ("premiere", "Premiere va Navbat"),
            ("diagnostics", "Diagnostika"),
        ):
            btn = ttk.Button(
                sidebar,
                text=label,
                style="NavActive.TButton" if stage_id == "projects" else "Nav.TButton",
                command=lambda sid=stage_id: self._switch_stage(sid),
            )
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[stage_id] = btn

        tk.Frame(sidebar, bg=border, height=1).pack(fill="x", padx=14, pady=14)
        tk.Label(
            sidebar, text="XAVFSIZLIK", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(0, 6))
        tk.Label(
            sidebar,
            text="Asl fayllar himoyalangan | Mahalliy rejim | Bulutga uzatish yo'q",
            bg=surface,
            fg=good,
            justify="left",
            anchor="w",
            wraplength=175,
            font=("Segoe UI", 8),
            padx=16,
            pady=4,
        ).pack(fill="x")

        tk.Frame(sidebar, bg=surface).pack(fill="both", expand=True)
        self.account_button = ttk.Button(
            sidebar,
            text="Litsenziya va apparat",
            command=self.show_account_and_capabilities,
        )
        self.account_button.pack(fill="x", padx=12, pady=(0, 10))
        tk.Label(
            sidebar,
            text="STUDIO AI  |  KARIMOV PRODUCTION",
            bg=surface,
            fg="#6b7280",
            font=("Segoe UI", 7, "bold"),
        ).pack(anchor="w", padx=14, pady=(0, 14))

        # Column 1: Central Cinema Stage (Stacked frames via tkraise)
        stage_host = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        stage_host.grid(row=0, column=1, sticky="nsew", padx=5)
        stage_host.grid_rowconfigure(0, weight=1)
        stage_host.grid_columnconfigure(0, weight=1)

        projects_stage = tk.Frame(stage_host, bg=surface)
        montage_stage = tk.Frame(stage_host, bg=surface)
        premiere_stage = tk.Frame(stage_host, bg=surface)
        diag_stage = tk.Frame(stage_host, bg=surface)
        self.stage_frames = {
            "projects": projects_stage,
            "montage": montage_stage,
            "premiere": premiere_stage,
            "diagnostics": diag_stage,
        }
        for frame in self.stage_frames.values():
            frame.grid(row=0, column=0, sticky="nsew")

        # --- Stage 1: Projects ---
        projects_stage.grid_rowconfigure(2, weight=1)
        projects_stage.grid_columnconfigure(0, weight=1)
        top = tk.Frame(projects_stage, bg=surface)
        top.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 6))
        tk.Label(top, text="Loyihalar", bg=surface, fg=text, font=("Segoe UI", 15, "bold")).pack(
            side="left"
        )
        ttk.Button(top, text="Yangilash", command=self.refresh_projects).pack(side="right")
        tk.Label(
            projects_stage,
            text="Har bir ijodiy ish uchun alohida, tartibli loyiha va profil saqlanadi.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 9),
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 12))
        table_wrap = tk.Frame(projects_stage, bg=surface, padx=16)
        table_wrap.grid(row=2, column=0, sticky="nsew")
        table_wrap.grid_rowconfigure(0, weight=1)
        table_wrap.grid_columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table_wrap, columns=("created", "status"), show="tree headings", selectmode="browse"
        )
        self.tree.heading("#0", text="LOYIHA")
        self.tree.heading("created", text="YARATILGAN")
        self.tree.heading("status", text="HOLAT")
        self.tree.column("#0", width=230, minwidth=150)
        self.tree.column("created", width=128, minwidth=95)
        self.tree.column("status", width=82, minwidth=65)
        self.tree.grid(row=0, column=0, sticky="nsew")
        buttons = tk.Frame(projects_stage, bg=surface)
        buttons.grid(row=3, column=0, sticky="ew", padx=18, pady=16)
        ttk.Button(
            buttons, text="+  Yangi loyiha", style="Accent.TButton", command=self.create_dialog
        ).pack(side="left")
        ttk.Button(buttons, text="Loyihani ochish", command=self.open_project).pack(
            side="left", padx=(8, 0)
        )

        # --- Stage 2: AI Montage & 8 Profiles ---
        montage_top = tk.Frame(montage_stage, bg=surface)
        montage_top.pack(fill="x", padx=18, pady=(18, 8))
        tk.Label(
            montage_top,
            text="AI Auto Montaj va 8 ta profil",
            bg=surface,
            fg=text,
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        lang_bar = tk.Frame(montage_top, bg=surface)
        lang_bar.pack(side="right")
        for loc_code, loc_text in LOCALE_LABELS:
            ttk.Button(
                lang_bar,
                text=loc_text,
                width=5,
                command=lambda code=loc_code: self._set_profile_locale(code),
            ).pack(side="left", padx=(4, 0))

        tk.Label(
            montage_stage,
            text="Kerakli montaj profilini tanlang, subtitr tilini belgilang va AI montajni ishga tushiring.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=18, pady=(0, 12))

        grid_wrap = tk.Frame(montage_stage, bg=surface)
        grid_wrap.pack(fill="x", padx=18)
        grid_wrap.grid_columnconfigure(0, weight=1)
        grid_wrap.grid_columnconfigure(1, weight=1)
        self.profile_buttons = {}
        for idx, profile_id in enumerate(self.profile_catalog.profiles):
            btn = ttk.Button(
                grid_wrap,
                text=profile_id,
                command=lambda pid=profile_id: self._select_profile(pid),
            )
            btn.grid(row=idx // 2, column=idx % 2, sticky="ew", padx=3, pady=3)
            self.profile_buttons[profile_id] = btn

        self.profile_detail_label = tk.Label(
            montage_stage,
            text="",
            bg=surface_2,
            fg=text,
            font=("Segoe UI", 9),
            justify="left",
            anchor="w",
            wraplength=420,
            padx=14,
            pady=12,
        )
        self.profile_detail_label.pack(fill="x", padx=18, pady=(12, 14))

        sub_row = tk.Frame(montage_stage, bg=surface)
        sub_row.pack(fill="x", padx=18, pady=(0, 12))
        tk.Label(
            sub_row, text="Subtitr tili:", bg=surface, fg=muted, font=("Segoe UI", 9, "bold")
        ).pack(side="left")
        self.subtitle_combo = ttk.Combobox(
            sub_row,
            textvariable=self.subtitle_language_var,
            values=("uz", "ru", "en"),
            state="readonly",
            width=6,
        )
        self.subtitle_combo.pack(side="left", padx=(8, 8))
        self.transcript_button = ttk.Button(
            sub_row,
            text="Transkript fayli...",
            command=self.choose_transcript,
        )
        self.transcript_button.pack(side="right")

        action_box = tk.Frame(
            montage_stage, bg=surface_2, highlightthickness=1, highlightbackground=border
        )
        action_box.pack(fill="x", padx=18, pady=(0, 14))
        self.auto_button = ttk.Button(
            action_box,
            text="AI Auto Montajni yaratish",
            style="Accent.TButton",
            command=self.start_auto_montage,
        )
        self.auto_button.pack(fill="x", padx=14, pady=(14, 8))
        self.render_job_button = ttk.Button(
            action_box,
            text="Yakuniy videoni render qilish",
            command=self.start_render_job,
            state="disabled",
        )
        self.render_job_button.pack(fill="x", padx=14, pady=(0, 10))
        self.render_progress = ttk.Progressbar(
            action_box,
            variable=self.render_progress_var,
            maximum=100.0,
            mode="determinate",
        )
        self.render_progress.pack(fill="x", padx=14, pady=(0, 14))

        # --- Stage 3: Premiere Pro & Queue ---
        tk.Label(
            premiere_stage,
            text="Premiere Pro va Render Navbati",
            bg=surface,
            fg=text,
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=18, pady=(18, 6))
        tk.Label(
            premiere_stage,
            text="Timeline XML uzatish, qo‘lda tahrirlarni himoyalash (Snapshot) va sifat nazorati.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=18, pady=(0, 16))

        bridge_card = tk.Frame(
            premiere_stage, bg=surface_2, highlightthickness=1, highlightbackground=border
        )
        bridge_card.pack(fill="x", padx=18, pady=(0, 12))
        tk.Label(
            bridge_card,
            text="PREMIERE PRO BRIDGE",
            bg=surface_2,
            fg=accent,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(12, 8))
        self.bridge_button = ttk.Button(
            bridge_card, text="Premiere Bridge'ni yoqish", command=self.start_premiere_bridge
        )
        self.bridge_button.pack(fill="x", padx=14, pady=(0, 6))
        self.send_premiere_button = ttk.Button(
            bridge_card,
            text="XML'ni Premiere'ga uzatish",
            command=self.send_to_premiere,
            state="disabled",
        )
        self.send_premiere_button.pack(fill="x", padx=14, pady=(0, 6))
        self.timeline_v3_button = ttk.Button(
            bridge_card,
            text="Timeline V3 XML eksport",
            command=self.export_timeline_v3,
        )
        self.timeline_v3_button.pack(fill="x", padx=14, pady=(0, 6))
        self.snapshot_button = ttk.Button(
            bridge_card,
            text="Premiere Snapshot olish",
            command=self.capture_premiere_snapshot,
        )
        self.snapshot_button.pack(fill="x", padx=14, pady=(0, 14))

        ops_card = tk.Frame(
            premiere_stage, bg=surface_2, highlightthickness=1, highlightbackground=border
        )
        ops_card.pack(fill="x", padx=18, pady=(0, 12))
        tk.Label(
            ops_card,
            text="NAVBAT, SIFAT NAZORATI VA IJODIY XOTIRA",
            bg=surface_2,
            fg=muted,
            font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w", padx=14, pady=(12, 8))
        self.render_queue_button = ttk.Button(
            ops_card,
            text="Render navbati",
            command=self.manage_render_queue,
        )
        self.render_queue_button.pack(fill="x", padx=14, pady=(0, 6))
        self.qc_button = ttk.Button(
            ops_card,
            text="QC hisobotini ko'rish",
            command=self.show_qc_report,
        )
        self.qc_button.pack(fill="x", padx=14, pady=(0, 6))
        self.resume_button = ttk.Button(
            ops_card,
            text="Checkpointdan tiklash",
            command=self.resume_interrupted_job,
        )
        self.resume_button.pack(fill="x", padx=14, pady=(0, 6))
        self.memory_button = ttk.Button(
            ops_card,
            text="Ijodiy xotira (tasdiq/rad)",
            command=self.record_creative_feedback,
        )
        self.memory_button.pack(fill="x", padx=14, pady=(0, 14))

        # --- Stage 4: Diagnostics ---
        diag_top = tk.Frame(diag_stage, bg=surface)
        diag_top.pack(fill="x", padx=18, pady=(18, 6))
        tk.Label(
            diag_top,
            text="Tizim diagnostikasi",
            bg=surface,
            fg=text,
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        ttk.Button(
            diag_top, text="Tizimni tekshirish", style="Accent.TButton", command=self.diagnose
        ).pack(side="right")
        tk.Label(
            diag_stage,
            text="FFmpeg, Python muhiti, disk bo‘sh joyi va himoya qoidalarini tezkor tekshirish.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=18, pady=(0, 12))
        self.diag = tk.Text(
            diag_stage,
            height=18,
            bg="#0d0e12",
            fg="#d1d5db",
            insertbackground=text,
            relief="flat",
            font=("Consolas", 9),
            wrap="word",
            padx=14,
            pady=12,
            highlightthickness=1,
            highlightbackground=border,
        )
        self.diag.pack(fill="both", expand=True, padx=18, pady=(0, 18))
        self.diag.insert(
            "1.0",
            "Lokal konfiguratsiya yuklandi.\n"
            "Asl media avtomatik ochilmadi.\n"
            "Tekshirish uchun yuqoridagi «Tizimni tekshirish» tugmasini bosing.",
        )
        self.diag.configure(state="disabled")

        projects_stage.tkraise()

        # Column 2: Persistent Right Inspector (Media, Preview & Status Monitor)
        inspector = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        inspector.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        inspector.pack_propagate(False)
        tk.Label(
            inspector, text="INSPEKTOR", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(18, 4))
        tk.Label(
            inspector, text="Media va preview", bg=surface, fg=text, font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=16)

        self.active = tk.Label(
            inspector,
            text="Faol loyiha: hali tanlanmagan",
            bg=surface_2,
            fg="#d1d5db",
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=266,
            padx=12,
            pady=12,
        )
        self.active.pack(fill="x", padx=14, pady=(12, 12))

        ttk.Button(inspector, text="Media indeksini tanlash", command=self.select_media_index).pack(
            fill="x", padx=14, pady=(0, 8)
        )
        self.media_status = tk.Label(
            inspector,
            text="Indeks ulanmagan. Faqat JSON metadata o'qiladi.",
            bg=surface,
            fg=muted,
            font=("Segoe UI", 8),
            justify="left",
            wraplength=268,
        )
        self.media_status.pack(anchor="w", padx=16, pady=(0, 10))

        self.video_combo = ttk.Combobox(inspector, state="readonly")
        self.video_combo.pack(fill="x", padx=14, pady=(0, 10))
        self.video_combo.set("Avval media indeksini tanlang")

        self.render_button = ttk.Button(
            inspector,
            text="Sinov videosini yaratish",
            style="Accent.TButton",
            command=self.render_preview,
        )
        self.render_button.pack(fill="x", padx=14, pady=(2, 8))
        self.open_button = ttk.Button(inspector, text="Videoni ko'rish", command=self.open_preview)
        self.open_button.pack(fill="x", padx=14)

        tk.Frame(inspector, bg=border, height=1).pack(fill="x", padx=14, pady=16)
        tk.Label(
            inspector, text="JARAYON HOLATI", bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(0, 8))

        status_box = tk.Frame(
            inspector, bg=surface_2, highlightthickness=1, highlightbackground=border
        )
        status_box.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.preview_status = tk.Label(
            status_box,
            text="Eksport hali bajarilmagan.",
            bg=surface_2,
            fg="#cbd5e1",
            font=("Segoe UI", 8),
            justify="left",
            anchor="nw",
            wraplength=256,
            padx=12,
            pady=12,
        )
        self.preview_status.pack(fill="both", expand=True)

        footer = tk.Frame(outer, bg=bg)
        footer.pack(fill="x", pady=(12, 0))
        tk.Label(
            footer, text="ASL MEDIA: FAQAT O'QISH", bg=bg, fg=good, font=("Segoe UI", 8, "bold")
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
        active_locale: ProfileLocale = getattr(self, "profile_locale", "uz")
        copy = UI_DIALOG_COPY[active_locale]
        dialog.title(copy["dialog_title"])
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=22)
        frame.pack(fill="both", expand=True)

        title_lbl = ttk.Label(frame, text=copy["project_label"], style="PanelTitle.TLabel")
        title_lbl.pack(anchor="w")
        hint_lbl = ttk.Label(frame, text=copy["project_hint"], style="Muted.TLabel")
        hint_lbl.pack(anchor="w", pady=(4, 8))
        entry = ttk.Entry(frame, width=46)
        entry.pack(fill="x", pady=(0, 14))
        entry.focus_set()

        header_row = ttk.Frame(frame, style="Panel.TFrame")
        header_row.pack(fill="x")
        prof_lbl = ttk.Label(header_row, text=copy["profile_label"], style="PanelTitle.TLabel")
        prof_lbl.pack(side="left")

        locale_var = tk.StringVar(value=active_locale)
        lang_row = ttk.Frame(header_row, style="Panel.TFrame")
        lang_row.pack(side="right")

        profile_by_label: dict[str, CreativeProfile] = {}

        def _build_profile_choices(loc: ProfileLocale) -> tuple[str, ...]:
            profile_by_label.clear()
            for profile in self.profile_catalog.profiles.values():
                loc_name, loc_type, _ = localize_profile_fields(
                    profile.profile_id,
                    profile.name,
                    profile.project_type,
                    profile.description,
                    loc,
                )
                label = f"{loc_name}  |  {loc_type}"
                profile_by_label[label] = profile
            return tuple(profile_by_label)

        profile_labels = _build_profile_choices(active_locale)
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
        _, _, default_desc = localize_profile_fields(
            default_profile.profile_id,
            default_profile.name,
            default_profile.project_type,
            default_profile.description,
            active_locale,
        )
        description = tk.StringVar(value=default_desc)
        ttk.Label(frame, textvariable=description, style="Muted.TLabel", wraplength=360).pack(
            anchor="w", pady=(0, 14)
        )

        def update_description(_event: object = None) -> None:
            selected = profile_by_label.get(profile_choice.get())
            if selected is not None:
                loc_raw = locale_var.get()
                loc: ProfileLocale = loc_raw if loc_raw in ("uz", "en", "ru") else "uz"  # type: ignore[assignment]
                _, _, loc_desc = localize_profile_fields(
                    selected.profile_id,
                    selected.name,
                    selected.project_type,
                    selected.description,
                    loc,
                )
                description.set(loc_desc)

        def switch_locale(next_loc: ProfileLocale) -> None:
            current_selected = profile_by_label.get(profile_choice.get())
            target_id = (
                current_selected.profile_id
                if current_selected is not None
                else default_profile.profile_id
            )
            self.profile_locale = next_loc
            locale_var.set(next_loc)
            loc_copy = UI_DIALOG_COPY[next_loc]
            dialog.title(loc_copy["dialog_title"])
            title_lbl.configure(text=loc_copy["project_label"])
            hint_lbl.configure(text=loc_copy["project_hint"])
            prof_lbl.configure(text=loc_copy["profile_label"])
            cancel_btn.configure(text=loc_copy["cancel"])
            create_btn.configure(text=loc_copy["create"])
            new_labels = _build_profile_choices(next_loc)
            profile_combo.configure(values=new_labels)
            matched_label = next(
                (lbl for lbl, prof in profile_by_label.items() if prof.profile_id == target_id),
                new_labels[0],
            )
            profile_choice.set(matched_label)
            update_description()

        for loc_code, loc_text in LOCALE_LABELS:
            ttk.Radiobutton(
                lang_row,
                text=loc_text,
                value=loc_code,
                variable=locale_var,
                command=lambda code=loc_code: switch_locale(code),
            ).pack(side="left", padx=(4, 0))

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
            loc_raw = locale_var.get()
            loc: ProfileLocale = loc_raw if loc_raw in ("uz", "en", "ru") else "uz"  # type: ignore[assignment]
            self.profile_locale = loc
            self._refresh_profile_cards()
            loc_name, _, _ = localize_profile_fields(
                selected_profile.profile_id,
                selected_profile.name,
                selected_profile.project_type,
                selected_profile.description,
                loc,
            )
            dialog.destroy()
            self.refresh_projects()
            self.tree.selection_set(payload["project_id"])
            self.active.configure(
                text=(
                    f"Faol loyiha: {payload['title']}\nProfil: {loc_name}\n{folder}"
                )
            )
            messagebox.showinfo("Tayyor", f"Loyiha yaratildi:\n{folder}", parent=self.root)

        row = ttk.Frame(frame, style="Panel.TFrame")
        row.pack(fill="x")
        cancel_btn = ttk.Button(row, text=copy["cancel"], command=dialog.destroy)
        cancel_btn.pack(side="right")
        create_btn = ttk.Button(row, text=copy["create"], command=save)
        create_btn.pack(side="right", padx=(0, 8))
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
        self._refresh_profile_cards()
        loc: ProfileLocale = getattr(self, "profile_locale", "uz")
        loc_name, _, _ = localize_profile_fields(
            profile.profile_id,
            profile.name,
            profile.project_type,
            profile.description,
            loc,
        )
        self.active.configure(
            text=(
                f"Faol loyiha: {payload.get('title', folder.name)}\n"
                f"Profil: {loc_name}\n{folder}"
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
        self.send_premiere_button.configure(state="disabled")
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

    def _refresh_license_badge(self) -> None:
        decision = evaluate_local_license()
        if decision.state == "active":
            plan_label = (decision.plan or "active").upper()
            self.license_badge_frame.configure(bg="#12352f", highlightbackground="#20584a")
            self.license_badge_label.configure(
                text=f"FAOL · {plan_label}",
                bg="#12352f",
                fg=THEME["good"],
            )
        elif decision.state == "expired":
            self.license_badge_frame.configure(bg="#3b2611", highlightbackground="#a16207")
            self.license_badge_label.configure(
                text="MUDDATI TUGAGAN",
                bg="#3b2611",
                fg="#fbbf24",
            )
        else:
            self.license_badge_frame.configure(bg="#2b1e16", highlightbackground="#92400e")
            self.license_badge_label.configure(
                text="FAOLLASHTIRILMAGAN",
                bg="#2b1e16",
                fg="#f59e0b",
            )

    def _ensure_license_for_job(self) -> bool:
        allowed, message = check_job_license_gate(self.active_profile_id)
        self._refresh_license_badge()
        if allowed:
            return True
        open_dialog = messagebox.askyesno(
            "Litsenziya talab qilinadi",
            f"{message}\n\nHozir litsenziyani faollashtirish oynasini ochasizmi?",
            parent=self.root,
        )
        if open_dialog:
            self.show_account_and_capabilities()
        return False

    def start_auto_montage(self) -> None:
        if self.auto_running or self.rendering:
            return
        if not self._ensure_license_for_job():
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
        self.send_premiere_button.configure(state="disabled")
        self.auto_running = True
        self.auto_button.configure(state="disabled")
        self.preview_status.configure(
            text=f"AI tahlil boshlandi: {video_count} ta video. Jarayon fonda ishlaydi..."
        )
        raw_lang = self.subtitle_language_var.get().strip().lower()
        sub_lang: SupportedLanguage = (
            raw_lang if raw_lang in {"uz", "ru", "en"} else "uz"  # type: ignore[assignment]
        )
        loaded_memory = load_creative_memory()
        self.auto_thread = threading.Thread(
            target=self._auto_worker,
            args=(
                self.media_index_path,
                self.config,
                self.policy,
                self.active_profile_id,
                self.auto_results,
            ),
            kwargs={
                "subtitle_language": sub_lang,
                "transcript_path": self.transcript_path,
                "creative_memory": loaded_memory,
                "user_sequence_snapshot": self.user_sequence_snapshot,
            },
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
        *,
        subtitle_language: SupportedLanguage = "uz",
        transcript_path: Path | None = None,
        creative_memory: HybridCreativeMemory | None = None,
        user_sequence_snapshot: SequenceSnapshot | None = None,
    ) -> None:
        run_auto_worker(
            index_path,
            config,
            policy,
            profile_id,
            results,
            pipeline=run_auto_pipeline,
            subtitle_language=subtitle_language,
            transcript_path=transcript_path,
            creative_memory=creative_memory,
            user_sequence_snapshot=user_sequence_snapshot,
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

    def start_render_job(self) -> None:
        if self.rendering or self.auto_running:
            return
        if not self._ensure_license_for_job():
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
        capability_note = ""
        with contextlib.suppress(Exception):
            from .render.executor import preflight_render_capabilities

            ffmpeg_candidate = self.config.ffmpeg_exe if self.config.ffmpeg_exe.is_file() else None
            advice = preflight_render_capabilities(
                job,
                output_root=self.policy.output_root,
                ffmpeg_path=ffmpeg_candidate,
            )
            encoder_label = advice.preferred_video_encoder or advice.preferred_render_path
            capability_note = f"Enkoder tavsiyasi: {encoder_label}\n"
        approved = messagebox.askyesno(
            "Yakuniy video renderi",
            f"Davomiylik: {duration:.1f} soniya\n"
            f"Audio manbalari: {audio_count} ta\n"
            f"{capability_note}"
            f"Natija: {job.output_path}\n\n"
            "FFmpeg lokal kompyuterda ishga tushadi. Asl video va audio fayllar "
            "faqat o'qiladi. Mavjud fayl ustidan yozilmaydi. Renderni boshlaysizmi?",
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
        self.open_button.configure(state="disabled")
        self.video_combo.configure(state="disabled")
        self.root.configure(cursor="watch")
        self.preview_status.configure(
            text=(
                "Yakuniy render boshlandi. Progress tekshiruvdan o'tgan "
                "kadrlar bo'yicha ko'rsatiladi..."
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
            try:
                bridge = PremiereBridge(
                    self.policy.output_root,
                    bridge_dir=default_bridge_dir(),
                )
            except TypeError:
                bridge = PremiereBridge(self.policy.output_root)
            try:
                host, port = bridge.start()
            except OSError:
                host, port = bridge.start(port=0)
        except (OSError, ValueError) as exc:
            self.preview_status.configure(text=f"Bridge ishga tushmadi: {exc}")
            return
        self.premiere_bridge = bridge
        self.preview_status.configure(
            text=f"Bridge ishlayapti: http://{host}:{port}\nPort: {port} | Token: {bridge.token}\n"
            "Premiere panelida port va tokenni kiriting."
        )
        self.bridge_button.configure(state="disabled")

    def export_timeline_v3(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="TimelineProject V3 JSON faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not selected:
            return
        try:
            report = load_and_export_timeline_v3(
                Path(selected),
                config=self.config,
                policy=self.policy,
                include_fcp7_xml=True,
            )
        except (OSError, ValueError, PermissionError, WeddingEditorError) as exc:
            messagebox.showerror("Timeline V3 eksporti bajarilmadi", str(exc), parent=self.root)
            return
        xml_path = report.get("fcp7_xml")
        if isinstance(xml_path, str) and xml_path:
            self.auto_xml_path = Path(xml_path)
            self.send_premiere_button.configure(state="normal")
        self.preview_status.configure(
            text=(
                f"TIMELINE V3 TAYYOR | {report['video_clip_count']} video | "
                f"{report['audio_clip_count']} audio | {report['transition_count']} transition\n"
                f"XML: {xml_path or report['edl_v3_json']}"
            )
        )

    def show_qc_report(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="QC hisoboti (qc_report.json) faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not selected:
            return
        try:
            summary = format_qc_summary(Path(selected))
        except (OSError, ValueError) as exc:
            messagebox.showerror("QC hisoboti o'qilmadi", str(exc), parent=self.root)
            return
        messagebox.showinfo("Sifat nazorati (QC)", summary, parent=self.root)

    def resume_interrupted_job(self) -> None:
        cp_path = filedialog.askopenfilename(
            parent=self.root,
            title="Checkpoint (orchestration_checkpoint.json) faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not cp_path:
            return
        index_path = filedialog.askopenfilename(
            parent=self.root,
            title="Media index (media_index.json) faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not index_path:
            return
        try:
            res = resume_job_service(
                Path(cp_path),
                Path(index_path),
                config=self.config,
                policy=self.policy,
            )
        except (OSError, ValueError, WeddingEditorError) as exc:
            messagebox.showerror("Checkpoint tiklanmadi", str(exc), parent=self.root)
            return
        self.preview_status.configure(
            text=f"TIKLANDI | Job {res['job_id']} | Holat: {res['job_state']}"
        )

    def choose_transcript(self) -> None:
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="ASR transkript (JSON yoki TXT) faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("Transcript files", "*.json *.txt"), ("All files", "*.*")],
        )
        if not selected:
            return
        candidate = Path(selected).resolve()
        if self.policy.role_of(candidate) not in {PathRole.SOURCE, PathRole.OUTPUT}:
            messagebox.showerror(
                "Transkript ruxsati yo'q",
                "Transkript fayli tasdiqlangan SOURCE yoki OUTPUT ichida bo'lishi kerak.",
                parent=self.root,
            )
            return
        self.transcript_path = candidate
        self.preview_status.configure(text=f"Transkript tanlandi: {candidate.name}")

    def manage_render_queue(self) -> None:
        summary = list_render_queue_summary(self.config, self.policy)
        add_job = messagebox.askyesno(
            "Render navbati",
            f"{summary}\n\nYangi render_job.json manifestini navbatga qo'shasizmi?",
            parent=self.root,
        )
        if not add_job:
            return
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="RenderJob manifest (render_job.json) faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not selected:
            return
        try:
            entry = enqueue_and_run_render_service(
                Path(selected),
                config=self.config,
                policy=self.policy,
                run_immediately=False,
            )
        except (OSError, ValueError, PermissionError, WeddingEditorError) as exc:
            messagebox.showerror("Render navbati xatosi", str(exc), parent=self.root)
            return
        self.preview_status.configure(
            text=f"NAVBATGA QO'SHILDI | {entry['job_id']} | Holat: {entry['state']}"
        )

    def show_account_and_capabilities(self) -> None:
        device_id = get_or_create_device_id()
        try:
            hardware_info = build_capabilities_summary(self.config, self.active_profile_id)
        except Exception as exc:
            hardware_info = f"Apparat ma'lumoti olinmadi: {exc}"

        dialog = tk.Toplevel(self.root)
        dialog.title("Studio AI — Litsenziya va apparat")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        frame = ttk.Frame(dialog, style="Panel.TFrame", padding=20)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Litsenziya holati", style="PanelTitle.TLabel").pack(anchor="w")
        summary_var = tk.StringVar(value=format_license_summary(device_id=device_id))
        ttk.Label(frame, textvariable=summary_var, style="Muted.TLabel", wraplength=460, justify="left").pack(
            anchor="w", pady=(6, 8)
        )

        def copy_device_id() -> None:
            self.root.clipboard_clear()
            self.root.clipboard_append(device_id)
            status_var.set("Qurilma ID buferga nusxalandi.")

        dev_row = ttk.Frame(frame, style="Panel.TFrame")
        dev_row.pack(fill="x", pady=(0, 12))
        ttk.Label(dev_row, text=f"Qurilma ID: {device_id}", style="TLabel").pack(side="left")
        ttk.Button(dev_row, text="Nusxalash", command=copy_device_id).pack(side="right")

        ttk.Label(frame, text="Bulut orqali faollashtirish", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Email manzili", style="Muted.TLabel").pack(anchor="w", pady=(6, 2))
        email_entry = ttk.Entry(frame, width=54)
        current_decision = evaluate_local_license(device_id=device_id)
        if current_decision.account_email:
            email_entry.insert(0, current_decision.account_email)
        email_entry.pack(fill="x")

        ttk.Label(frame, text="Aktivatsiya kaliti (KP-...)", style="Muted.TLabel").pack(anchor="w", pady=(8, 2))
        key_entry = ttk.Entry(frame, width=54, show="*")
        key_entry.pack(fill="x")

        ttk.Label(frame, text="Server URL", style="Muted.TLabel").pack(anchor="w", pady=(8, 2))
        url_entry = ttk.Entry(frame, width=54)
        url_entry.insert(0, DEFAULT_CLOUD_URL)
        url_entry.pack(fill="x")

        status_var = tk.StringVar(value="")
        ttk.Label(frame, textvariable=status_var, style="Muted.TLabel", wraplength=460).pack(
            anchor="w", pady=(8, 4)
        )

        def do_activate() -> None:
            try:
                decision = activate_cloud_license_service(
                    email_entry.get(),
                    key_entry.get(),
                    cloud_url=url_entry.get(),
                )
            except (ValueError, LicenseVerificationError) as exc:
                status_var.set(f"Xatolik: {exc}")
                return
            key_entry.delete(0, "end")
            summary_var.set(format_license_summary(device_id=device_id))
            self._refresh_license_badge()
            if decision.state == "active":
                status_var.set("Muvaffaqiyatli faollashtirildi!")
            else:
                status_var.set(f"Faollashtirilmadi: {decision.state} ({decision.reason})")

        def do_logout() -> None:
            clear_cloud_license_service()
            summary_var.set(format_license_summary(device_id=device_id))
            self._refresh_license_badge()
            status_var.set("Bulut sessiyasi tozalandi.")

        btn_row = ttk.Frame(frame, style="Panel.TFrame")
        btn_row.pack(fill="x", pady=(6, 12))
        ttk.Button(btn_row, text="Faollashtirish", command=do_activate).pack(side="left")
        ttk.Button(btn_row, text="Hisobdan chiqish", command=do_logout).pack(side="left", padx=(8, 0))
        ttk.Button(btn_row, text="Yopish", command=dialog.destroy).pack(side="right")

        ttk.Label(frame, text="Apparat tavsiyasi", style="PanelTitle.TLabel").pack(anchor="w")
        ttk.Label(frame, text=hardware_info, style="Muted.TLabel", wraplength=460, justify="left").pack(
            anchor="w", pady=(4, 0)
        )

    def record_creative_feedback(self) -> None:
        summary = summarize_creative_memory_service()
        approved = messagebox.askyesno(
            "Gibrid ijodiy xotira",
            f"{summary}\n\nOxirgi '{self.active_profile_id}' profil montaj natijasini "
            "maqullaysizmi? (Ha = tasdiqlash, Yo'q = sekin/rad etish)",
            parent=self.root,
        )
        result = record_creative_feedback_service(
            self.active_profile_id,
            suggestion_kind="gui_auto_edit_pacing",
            accepted=bool(approved),
            pacing_delta_seconds=0.0 if approved else 0.4,
            note="GUI orqali foydalanuvchi bahosi",
        )
        self.preview_status.configure(
            text=(
                f"IJODIY XOTIRA YANGILANDI | {result['profile_id']} | "
                f"+{result['accepted_count']} / -{result['rejected_count']}"
            )
        )

    def capture_premiere_snapshot(self) -> None:
        if self.premiere_bridge is not None:
            latest_fn = getattr(
                self.premiere_bridge,
                "latest_sequence_snapshot",
                getattr(self.premiere_bridge, "get_latest_snapshot", None),
            )
            latest = latest_fn() if callable(latest_fn) else None
            if isinstance(latest, dict):
                try:
                    self.user_sequence_snapshot = SequenceSnapshot.model_validate(latest)
                except ValueError as exc:
                    messagebox.showerror("Snapshot xatosi", str(exc), parent=self.root)
                    return
                clip_count = sum(len(t.clips) for t in self.user_sequence_snapshot.tracks)
                self.preview_status.configure(
                    text=(
                        f"PREMIERE NUSXASI OLINDI | {clip_count} klip "
                        "(qo'lda tahrirlar keyingi montajda saqlanadi)"
                    )
                )
                return
            enqueue_fn = getattr(self.premiere_bridge, "enqueue_inspect_sequence", None)
            if callable(enqueue_fn):
                cmd = enqueue_fn("")
                self.preview_status.configure(
                    text=(
                        f"Premiere panelidan snapshot so'raldi ({cmd.get('id', 'ok')}). "
                        "Yuborilgach yana bosing yoki JSON fayl tanlang."
                    )
                )
                return
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Premiere sequence_snapshot.json faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[("JSON files", "*.json")],
        )
        if not selected:
            return
        try:
            snapshot = load_snapshot_from_file_service(Path(selected), policy=self.policy)
        except (OSError, ValueError, PermissionError) as exc:
            messagebox.showerror("Snapshot o'qilmadi", str(exc), parent=self.root)
            return
        self.user_sequence_snapshot = snapshot
        clip_count = sum(len(t.clips) for t in snapshot.tracks)
        self.preview_status.configure(
            text=(
                f"SNAPSHOT YUKLANDI | {snapshot.sequence_name} | "
                f"{clip_count} klip himoyaga olindi"
            )
        )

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
