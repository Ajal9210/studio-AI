"""Lokal Tkinter GUI: loyiha papkalarini boshqarish, onboarding va diagnostika.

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
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING

from . import gui_media
from .automation import run_auto_pipeline
from .bridge_pairing import BridgeCredentialStore
from .cloud.connector import (
    CloudConfig,
    CloudConnector,
    CloudConnectorError,
    DEFAULT_CLOUD_API_URL,
    desktop_capabilities,
)
from .cloud.session import CloudSessionStore, TokenStoreError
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
from .core.source_reader import SourceReader
from .doctor import Check, run_doctor
from .gui_media import (
    _read_media_index,
    _resolve_indexed_source,
    build_video_choices,
    count_video_records,
    create_media_index,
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
from .localization import (
    available_languages,
    language_code_for_label,
    language_label,
    load_language,
    save_language,
    translate,
)
from .orchestration import (
    DesktopPipelinePlan,
    JobCheckpoint,
    JobState,
    build_desktop_pipeline_plan,
    run_desktop_pipeline_job,
)
from .premiere_bridge import PremiereBridge
from .premiere_ingest import build_premiere_media_index
from .premiere_project_store import PremiereProjectStore, PremiereProjectStoreError
from .premiere_snapshot_restore import (
    RESTORE_LIMITATIONS,
    PremiereRestoreError,
    build_restore_xml,
)
from .render.executor import RenderExecutionResult
from .render.plan import RenderJob
from .render.progress import RenderProgress

if TYPE_CHECKING:
    from .licensing.runtime import LicenseRuntime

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


def _create_license_runtime() -> LicenseRuntime:
    """Lazy import keeps non-licensing GUI helpers importable in minimal test envs."""
    from .licensing.runtime import create_license_runtime

    return create_license_runtime()


class WeddingEditorWindow:
    def __init__(self, root: tk.Tk, config: AppConfig, policy: ProtectionPolicy) -> None:
        self.root, self.config, self.policy = root, config, policy
        self.profile_catalog: CreativeProfileCatalog = load_profile_catalog()
        self.active_profile_id = self.profile_catalog.default_profile
        self.projects: dict[str, tuple[Path, dict[str, str]]] = {}
        self.media_index_path: Path | None = None
        self.active_source_root: Path | None = None
        self.active_project_path: Path | None = None
        self.active_project_payload: dict[str, str] | None = None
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
        self.ai_core_results: queue.Queue[
            tuple[bool, dict[str, object] | Exception]
        ] = queue.Queue()
        self.ai_core_cancel_event = threading.Event()
        self.ai_core_resume_plan: DesktopPipelinePlan | None = None
        self.ai_core_resume_checkpoint: JobCheckpoint | None = None
        self.auto_xml_path: Path | None = None
        self.auto_thread: threading.Thread | None = None
        self.premiere_bridge: PremiereBridge | None = None
        self.current_premiere_snapshot: dict[str, object] | None = None
        self.premiere_inspection_queue: queue.Queue[dict[str, object]] = queue.Queue(maxsize=1)
        self.premiere_version_queue: queue.Queue[dict[str, object]] = queue.Queue(maxsize=8)
        self.cloud_session_store = CloudSessionStore()
        root.report_callback_exception = self._handle_tk_callback_exception
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.title("Studio AI")
        root.geometry("1280x800")
        root.minsize(1080, 700)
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
        self.root.after(2600, self._show_first_run_guide)
        self.root.after(15_000, self._cloud_heartbeat_tick)

    def _report_safe_diagnostic(
        self, error_code: str, action: str, error: BaseException | None = None
    ) -> None:
        """Persist and retry a privacy-filtered diagnostic without asking users for JSON."""
        try:
            import hashlib

            exception_type = type(error).__name__ if error is not None else "Unknown"
            fingerprint = hashlib.sha256(
                f"{error_code}:{exception_type}".encode("utf-8")
            ).hexdigest()
            report = {
                "error_code": error_code,
                "safe_message": "Studio AI ish jarayonida kutilmagan xatolik yuz berdi.",
                "action": action,
                "fingerprint": fingerprint,
                "app_version": CloudConfig.from_environment().app_version,
                "platform": "windows",
                "created_at": datetime.now().astimezone().isoformat(),
            }
            report_dir = self.cloud_session_store.data_dir / "diagnostics"
            report_dir.mkdir(parents=True, exist_ok=True)
            report_path = report_dir / f"{fingerprint}.json"
            if not report_path.exists():
                temporary = report_path.with_suffix(".tmp")
                temporary.write_text(
                    json.dumps(report, ensure_ascii=False, sort_keys=True),
                    encoding="utf-8",
                )
                os.replace(temporary, report_path)

            try:
                saved = self.cloud_session_store.load_settings()
                token = self.cloud_session_store.load_token()
            except TokenStoreError:
                return
            # Error reports stay local unless the user explicitly opted in.
            # Merely connecting a Cloud account is not consent to upload diagnostics.
            if saved.get("diagnostics_upload_consent") is not True:
                return
            base_url = str(saved.get("base_url") or DEFAULT_CLOUD_API_URL).strip()
            if token and base_url:
                threading.Thread(
                    target=self._flush_diagnostic_queue,
                    args=(base_url, token),
                    name="studio-error-report",
                    daemon=True,
                ).start()
        except Exception:
            # Diagnostics must never interrupt local editing or project creation.
            return

    def _flush_diagnostic_queue(self, base_url: str, token: str) -> None:
        """Retry locally queued safe reports; remove each only after API acceptance."""
        try:
            settings = self.cloud_session_store.load_settings()
        except TokenStoreError:
            return
        if settings.get("diagnostics_upload_consent") is not True:
            return
        report_dir = self.cloud_session_store.data_dir / "diagnostics"
        try:
            connector = CloudConnector(CloudConfig(base_url, token))
            for report_path in sorted(report_dir.glob("*.json"))[:25]:
                try:
                    report = json.loads(report_path.read_text(encoding="utf-8"))
                    connector.report_error(
                        error_code=str(report["error_code"]),
                        safe_message=str(report["safe_message"]),
                        action=str(report["action"]),
                        fingerprint=str(report["fingerprint"]),
                    )
                    report_path.unlink()
                except (OSError, ValueError, KeyError, TypeError, CloudConnectorError):
                    # Keep failed reports for the next connection attempt.
                    continue
        except (CloudConnectorError, OSError, ValueError):
            return

    def _handle_tk_callback_exception(
        self, exc_type: type[BaseException], exc_value: BaseException, traceback_obj: object
    ) -> None:
        self._report_safe_diagnostic("GUI_CALLBACK_FAILED", "gui_callback", exc_value)
        messagebox.showerror(
            "Studio AI xatoligi",
            "Bu amalni bajarishda xatolik yuz berdi. Ma’lumotlaringiz o‘zgartirilmadi. "
            "Cloud API ishlayotgan va hisobingiz ulangan bo‘lsa, xavfsiz diagnostika yuboriladi.",
            parent=self.root,
        )

    def change_language(self, _event: object | None = None) -> None:
        code = language_code_for_label(self.language_var.get())
        if code is None or code == self.language:
            return
        try:
            save_language(code)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Til sozlamasi", str(exc), parent=self.root)
            return
        self.language = code
        messagebox.showinfo(
            "Til sozlamasi",
            "Tanlangan til keyingi ishga tushirishda qo‘llanadi.",
            parent=self.root,
        )

    def show_guide(self) -> None:
        lines = [
            translate("guide_1", self.language),
            translate("guide_2", self.language),
            translate("guide_3", self.language),
            translate("guide_4", self.language),
            translate("guide_5", self.language),
            "Asl foto, video va audio fayllar o‘zgartirilmaydi. Natijalar faqat output papkasiga yoziladi.",
        ]
        messagebox.showinfo(
            translate("guide_title", self.language),
            "\n\n".join(lines),
            parent=self.root,
        )

    def _show_first_run_guide(self) -> None:
        marker = self.cloud_session_store.data_dir / "onboarding-v1.done"
        if marker.exists():
            return
        self.show_guide()
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("shown\n", encoding="utf-8")
        except OSError:
            # The guide remains available from the header button on every launch.
            return

    def _build(self) -> None:
        if not hasattr(self, "language"):
            self.language = load_language()
        bg = "#0b0b13"
        surface = "#151522"
        surface_2 = "#202033"
        border = "#34334c"
        text = "#f3f0fb"
        muted = "#a6a1b5"
        accent = "#b18aff"
        good = "#61dfb3"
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
            text=translate("brand_title", self.language),
            bg=bg,
            fg=text,
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w", pady=(3, 0))
        tk.Label(
            brand,
            text=translate("brand_subtitle", self.language),
            bg=bg,
            fg=muted,
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(2, 0))
        status = tk.Frame(header, bg="#12352f", highlightthickness=1, highlightbackground="#20584a")
        status.pack(side="right", anchor="center", padx=(12, 0), pady=8)
        tk.Label(
            status,
            text=translate("header_status", self.language),
            bg="#12352f",
            fg=good,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=9,
        ).pack()
        self.language_var = tk.StringVar(
            master=self.root,
            value=language_label(self.language),
        )
        self.language_box = ttk.Combobox(
            header,
            textvariable=self.language_var,
            values=[language_label(code) for code in available_languages()],
            state="readonly",
            width=12,
        )
        self.language_box.pack(side="right", padx=(0, 10), pady=8)
        self.language_box.bind("<<ComboboxSelected>>", self.change_language)

        content = tk.Frame(outer, bg=bg)
        content.pack(fill="both", expand=True)
        content.grid_columnconfigure(0, weight=0, minsize=190)
        content.grid_columnconfigure(1, weight=1, minsize=390)
        content.grid_columnconfigure(2, weight=0, minsize=280)
        content.grid_rowconfigure(0, weight=1)

        sidebar = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        tk.Label(
            sidebar, text=translate("work_area", self.language), bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(18, 10))
        for label, active in (
            (f"⌂   {translate('projects', self.language)}", True),
            (f"▤   {translate('media_library', self.language)}", False),
            (f"✦   {translate('ai_montage', self.language)}", False),
            (f"⇧   {translate('exports', self.language)}", False),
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
        tk.Label(
            sidebar, text="BOSHQARUV", bg=surface, fg=muted,
            font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(12, 6))
        for label, command in (
            ("Umumiy ko‘rinish", self._show_overview),
            ("Diagnostika markazi", self.diagnose),
            ("Integratsiyalar", self.open_cloud_dialog),
            ("Sozlamalar", self._show_settings),
        ):
            tk.Button(
                sidebar, text=label, command=command,
                bg=surface, fg=text, activebackground="#30466f",
                activeforeground="#ffffff", relief="flat", bd=0,
                anchor="w", padx=13, pady=9,
                font=("Segoe UI", 9), cursor="hand2",
            ).pack(fill="x", padx=9, pady=2)
        tk.Frame(sidebar, bg=border, height=1).pack(fill="x", padx=14, pady=14)
        tk.Label(
            sidebar, text=translate("security", self.language), bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(0, 8))
        tk.Label(
            sidebar,
            text=translate("security_note", self.language),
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
            text=translate("local_edition", self.language),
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
        tk.Label(top, text=translate("workspace_title", self.language), bg=surface, fg=text, font=("Segoe UI", 15, "bold")).pack(
            side="left"
        )
        ttk.Button(top, text=translate("first_steps", self.language), command=self.show_guide).pack(side="right", padx=(0, 8))
        ttk.Button(top, text=translate("refresh", self.language), command=self.refresh_projects).pack(side="right")
        ttk.Button(top, text=translate("cloud", self.language), command=self.open_cloud_dialog).pack(
            side="right", padx=(0, 8)
        )
        tk.Label(
            workspace,
            text=translate("workspace_subtitle", self.language),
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
        self.tree.heading("#0", text=translate("project", self.language))
        self.tree.heading("created", text=translate("created", self.language))
        self.tree.heading("status", text=translate("status", self.language))
        self.tree.column("#0", width=220, minwidth=140)
        self.tree.column("created", width=118, minwidth=95)
        self.tree.column("status", width=76, minwidth=65)
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree.bind("<Double-1>", lambda _event: self.open_project())
        self.tree.bind("<Return>", lambda _event: self.open_project())
        buttons = tk.Frame(workspace, bg=surface)
        buttons.grid(row=3, column=0, sticky="ew", padx=18, pady=16)
        ttk.Button(
            buttons, text=translate("new_project", self.language), style="Accent.TButton", command=self.create_dialog
        ).pack(side="left")
        ttk.Button(buttons, text=translate("open_project", self.language), command=self.open_project).pack(
            side="left", padx=(8, 0)
        )

        inspector = tk.Frame(content, bg=surface, highlightthickness=1, highlightbackground=border)
        inspector.grid(row=0, column=2, sticky="nsew", padx=(10, 0))
        inspector.pack_propagate(False)
        tk.Label(
            inspector, text=translate("process", self.language), bg=surface, fg=muted, font=("Segoe UI", 8, "bold")
        ).pack(anchor="w", padx=16, pady=(17, 5))
        tk.Label(
            inspector, text=translate("media_preview", self.language), bg=surface, fg=text, font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=16)
        self.active = tk.Label(
            inspector,
            text=translate("active_project_none", self.language),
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
        ttk.Button(inspector, text=translate("select_media_folder", self.language), command=self.select_media_index).pack(
            fill="x", padx=14, pady=(0, 8)
        )
        self.media_status = tk.Label(
            inspector,
            text=translate("media_folder_hint", self.language),
            bg=surface,
            fg=muted,
            font=("Segoe UI", 8),
            justify="left",
            wraplength=240,
        )
        self.media_status.pack(anchor="w", padx=16, pady=(0, 10))
        self.video_combo = ttk.Combobox(inspector, state="readonly")
        self.video_combo.pack(fill="x", padx=14, pady=(0, 10))
        self.video_combo.set(translate("select_media_folder_first", self.language))
        self.render_button = ttk.Button(
            inspector,
            text=translate("create_preview", self.language),
            style="Accent.TButton",
            command=self.render_preview,
        )
        self.render_button.pack(fill="x", padx=14, pady=(2, 7))
        self.open_button = ttk.Button(inspector, text=translate("watch_video", self.language), command=self.open_preview)
        self.open_button.pack(fill="x", padx=14)
        self.auto_button = ttk.Button(
            inspector,
            text=translate("auto_montage", self.language),
            style="Accent.TButton",
            command=self.start_ai_core_montage,
        )
        self.auto_button.pack(fill="x", padx=14, pady=(12, 5))
        self.ai_core_resume_button = ttk.Button(
            inspector,
            text=translate("review_approve", self.language),
            command=self.resume_ai_core_montage,
            state="disabled",
        )
        self.ai_core_resume_button.pack_forget()
        self.ai_core_cancel_button = ttk.Button(
            inspector,
            text=translate("cancel_process", self.language),
            command=self.cancel_ai_core_montage,
            state="disabled",
        )
        self.ai_core_cancel_button.pack_forget()
        self.render_job_button = ttk.Button(
            inspector,
            text=translate("render_final", self.language),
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
            inspector, text=translate("bridge_start", self.language), command=self.start_premiere_bridge
        )
        self.bridge_button.pack(fill="x", padx=14, pady=(0, 5))
        self.send_premiere_button = ttk.Button(
            inspector,
            text=translate("bridge_send", self.language),
            command=self.send_to_premiere,
            state="disabled",
        )
        self.send_premiere_button.pack(fill="x", padx=14, pady=(0, 5))
        self.version_history_button = ttk.Button(
            inspector,
            text="Timeline versiyalari",
            command=self.show_premiere_version_history,
            state="disabled",
        )
        self.version_history_button.pack(fill="x", padx=14, pady=(0, 5))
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
            "Asl media faqat siz tanlagan papkadan o‘qiladi.\n"
            "Xatoliklar bo‘yicha xavfsiz hisobotlar avval lokal saqlanadi.\n"
            "Cloud'ga yuborish faqat sozlamadagi alohida rozilik bilan yoqiladi.",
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

    def _show_overview(self) -> None:
        """Show a truthful overview based only on the current Desktop session."""
        window = tk.Toplevel(self.root)
        window.title("Studio AI | Umumiy ko‘rinish")
        window.configure(bg="#0b0b13")
        window.geometry("760x520")
        window.minsize(680, 460)
        window.transient(self.root)
        bg, surface, muted, accent = "#0b0b13", "#151522", "#a6a1b5", "#b18aff"
        tk.Label(
            window, text="STUDIO AI  /  BOSHQARUV MARKAZI",
            bg=bg, fg=accent, font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", padx=24, pady=(22, 4))
        tk.Label(
            window, text="Umumiy ko‘rinish", bg=bg, fg="#f3f0fb",
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w", padx=24)
        tk.Label(
            window,
            text="Holat faqat hozirgi Desktop sessiyasida mavjud ma’lumotlardan tuzildi.",
            bg=bg, fg=muted, font=("Segoe UI", 9),
        ).pack(anchor="w", padx=24, pady=(4, 18))
        try:
            cloud_token = self.cloud_session_store.load_token()
        except TokenStoreError:
            cloud_token = None
        active_project = (
            self.active_project_path.name if self.active_project_path else "Tanlanmagan"
        )
        process_state = (
            "Jarayon bajarilmoqda" if self.rendering or self.auto_running
            else "Faol jarayon yo‘q"
        )
        cards = (
            ("LOYIHALAR", str(len(self.projects)), "Ro‘yxatdagi lokal loyihalar"),
            ("FAOL LOYIHA", active_project, "Joriy tanlangan loyiha"),
            ("JARAYON", process_state, "Render va AI pipeline holati"),
            ("CLOUD", "Ulangan sessiya" if cloud_token else "Ulanmagan", "Hisob sessiyasi"),
            ("PREMIERE BRIDGE", "Faol" if self.premiere_bridge is not None else "Ishga tushirilmagan",
             "Lokal integratsiya holati"),
            ("DIAGNOSTIKA", "Tekshirilmagan", "Yangi tekshiruvni Diagnostika bo‘limidan boshlang"),
        )
        grid = tk.Frame(window, bg=bg)
        grid.pack(fill="both", expand=True, padx=24)
        for index, (heading, value, detail) in enumerate(cards):
            card = tk.Frame(grid, bg=surface, padx=16, pady=14)
            card.grid(row=index // 2, column=index % 2, sticky="nsew", padx=6, pady=6)
            tk.Label(card, text=heading, bg=surface, fg=accent,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w")
            tk.Label(card, text=value, bg=surface, fg="#f3f0fb",
                     font=("Segoe UI", 13, "bold"), wraplength=285,
                     justify="left").pack(anchor="w", pady=(8, 4))
            tk.Label(card, text=detail, bg=surface, fg=muted,
                     font=("Segoe UI", 8), wraplength=285,
                     justify="left").pack(anchor="w")
        for column in range(2):
            grid.grid_columnconfigure(column, weight=1)
        for row in range(3):
            grid.grid_rowconfigure(row, weight=1)
        actions = tk.Frame(window, bg=bg)
        actions.pack(fill="x", padx=24, pady=18)
        ttk.Button(
            actions, text="Diagnostikani ishga tushirish",
            command=lambda: (window.destroy(), self.diagnose()),
        ).pack(side="left")
        ttk.Button(
            actions, text="Loyihalarni yangilash",
            command=lambda: (self.refresh_projects(), window.destroy()),
        ).pack(side="left", padx=8)
        ttk.Button(actions, text="Yopish", command=window.destroy).pack(side="right")

    def _show_settings(self) -> None:
        """Expose existing Desktop preferences and account actions."""
        window = tk.Toplevel(self.root)
        window.title("Studio AI | Sozlamalar")
        window.configure(bg="#151522")
        window.resizable(False, False)
        window.transient(self.root)
        panel = tk.Frame(window, bg="#151522", padx=22, pady=20)
        panel.pack(fill="both", expand=True)
        tk.Label(panel, text="SOZLAMALAR", bg="#151522", fg="#b18aff",
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(panel, text="Desktop afzalliklari", bg="#151522", fg="#f3f0fb",
                 font=("Segoe UI", 17, "bold")).pack(anchor="w", pady=(4, 16))
        tk.Label(panel, text="Interfeys tili", bg="#151522", fg="#c8c3d4").pack(anchor="w")
        language_var = tk.StringVar(master=window, value=language_label(self.language))
        language_box = ttk.Combobox(
            panel, textvariable=language_var,
            values=[language_label(code) for code in available_languages()],
            state="readonly", width=28,
        )
        language_box.pack(fill="x", pady=(5, 14))

        def apply_language() -> None:
            self.language_var.set(language_var.get())
            self.change_language()
            window.destroy()

        ttk.Button(panel, text="Tilni saqlash", command=apply_language).pack(fill="x", pady=4)
        ttk.Button(
            panel, text="Cloud hisob sozlamalari",
            command=lambda: (window.destroy(), self.open_cloud_dialog()),
        ).pack(fill="x", pady=4)
        ttk.Button(panel, text="Qo‘llanma", command=self.show_guide).pack(fill="x", pady=4)

    def _cloud_heartbeat_tick(self) -> None:
        """Refresh the registered device heartbeat without reading local media."""
        try:
            settings = self.cloud_session_store.load_settings()
            token = self.cloud_session_store.load_token()
        except TokenStoreError:
            settings, token = {}, None
        base_url = str(settings.get("base_url", "")).strip()
        device_id = str(settings.get("device_id", "")).strip()
        if token and base_url and device_id:
            state = "busy" if self.rendering or self.auto_running else "ready"

            def send_heartbeat() -> None:
                try:
                    connector = CloudConnector(CloudConfig(base_url, token))
                    connector.heartbeat(device_id, state)
                    self._flush_diagnostic_queue(base_url, token)
                except (CloudConnectorError, OSError, ValueError):
                    # A transient outage is retried on the next scheduled heartbeat.
                    return

            threading.Thread(
                target=send_heartbeat, name="studio-cloud-heartbeat", daemon=True
            ).start()
        self.root.after(240_000, self._cloud_heartbeat_tick)

    def _sync_cloud_device_capabilities(self) -> None:
        """Publish the currently running local Bridge capability, never a guess."""
        try:
            settings = self.cloud_session_store.load_settings()
            token = self.cloud_session_store.load_token()
        except TokenStoreError:
            return
        base_url = str(settings.get("base_url", "")).strip()
        device_id = str(settings.get("device_id", "")).strip()
        if not (token and base_url and device_id):
            return
        capabilities = desktop_capabilities(
            premiere_bridge_active=self.premiere_bridge is not None
        )
        state = "busy" if self.rendering or self.auto_running else "ready"

        def sync() -> None:
            try:
                connector = CloudConnector(CloudConfig(base_url, token))
                connector.register_device(device_id, capabilities)
                connector.heartbeat(device_id, state)
            except (CloudConnectorError, OSError, ValueError):
                return

        threading.Thread(
            target=sync, name="studio-cloud-capability-sync", daemon=True
        ).start()

    def show_license_features(self) -> None:
        """Show the user's selected modules and each module's real implementation status."""
        feature_status = {
            "media_analyzer": ("AI Media Analyzer", "working"),
            "scene_intelligence": ("AI Scene Intelligence", "partial"),
            "synchronization": ("AI Synchronization", "in_progress"),
            "quality_control": ("AI Quality Control", "partial"),
            "creative_director": ("AI Creative Director", "in_progress"),
            "editing_engine": ("AI Editing Engine", "partial"),
            "motion_engine": ("AI Motion Engine", "in_progress"),
            "audio_engine": ("AI Audio Engine", "partial"),
            "text_engine": ("AI Text Engine", "in_progress"),
            "quality_inspector": ("AI Quality Inspector", "partial"),
        }
        try:
            settings = self.cloud_session_store.load_settings()
            token = self.cloud_session_store.load_token()
            if not token:
                messagebox.showinfo(
                    "Litsenziya imkoniyatlari",
                    "Tanlangan modullarni ko‘rish uchun avval Studio AI Cloud hisobiga kiring.",
                    parent=self.root,
                )
                return
            base_url = str(settings.get("base_url") or DEFAULT_CLOUD_API_URL)
            license_data = CloudConnector(CloudConfig(base_url, token)).get_license()
            selected_raw = license_data.get("selected_features", [])
            selected = set(selected_raw) if isinstance(selected_raw, list) else set()
            lines = [
                f"Reja: {license_data.get('plan_code', 'aniqlanmagan')}",
                f"Litsenziya holati: {license_data.get('subscription_status', 'aniqlanmagan')}",
                "",
            ]
            for code, (name, implementation) in feature_status.items():
                if code not in selected:
                    state = "✕ Tanlanmagan: litsenziyada yo‘q"
                elif implementation == "working":
                    state = "✓ Ishlaydi"
                elif implementation == "partial":
                    state = "◐ Qisman ishlaydi"
                else:
                    state = "◷ Jarayonda"
                lines.append(f"{name}: {state}")
            messagebox.showinfo(
                "Studio AI | Litsenziya imkoniyatlari",
                "\n".join(lines),
                parent=self.root,
            )
        except (CloudConnectorError, TokenStoreError, OSError, ValueError) as exc:
            messagebox.showwarning(
                "Litsenziya ma’lumotlari olinmadi",
                f"Cloud bilan bog‘lanib bo‘lmadi. {exc}",
                parent=self.root,
            )

    def open_cloud_dialog(self) -> None:
        """Open a local account dialog; passwords are used once and never stored."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Studio AI Cloud")
        dialog.configure(bg="#101722")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        panel = tk.Frame(dialog, bg="#182332", padx=22, pady=18)
        panel.pack(fill="both", expand=True)
        tk.Label(
            panel,
            text="STUDIO AI CLOUD",
            bg="#182332",
            fg="#9bb2ff",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w")
        tk.Label(
            panel,
            text="Cloud faqat vazifa metama'lumotlarini oladi. Asl foto va videolar lokal qoladi.",
            bg="#182332",
            fg="#b8c5d8",
            wraplength=440,
            justify="left",
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(6, 14))
        try:
            saved = self.cloud_session_store.load_settings()
            token = self.cloud_session_store.load_token()
        except TokenStoreError as exc:
            saved, token = {}, None
            initial_error = str(exc)
        else:
            initial_error = ""
        email_var = tk.StringVar(master=dialog)
        password_var = tk.StringVar(master=dialog)
        diagnostics_consent_var = tk.BooleanVar(
            master=dialog, value=saved.get("diagnostics_upload_consent") is True
        )
        status_var = tk.StringVar(
            master=dialog,
            value=initial_error
            or (
                "Saqlangan sessiya bor. Tekshirish uchun parolni qayta kiritish shart emas."
                if token
                else "Cloud hisobiga hali ulanilmagan."
            ),
        )

        def field(label: str, variable: tk.StringVar, *, secret: bool = False) -> None:
            tk.Label(panel, text=label, bg="#182332", fg="#dce6f6").pack(anchor="w")
            entry = ttk.Entry(panel, textvariable=variable, width=58, show="*" if secret else "")
            entry.pack(fill="x", pady=(4, 10))

        field("Email", email_var)
        field("Parol (faqat kirish vaqtida ishlatiladi)", password_var, secret=True)
        tk.Label(
            panel,
            text="Qurilma ID: " + self.cloud_session_store.load_or_create_device_id(),
            bg="#182332",
            fg="#8fa2bf",
            font=("Consolas", 8),
        ).pack(anchor="w", pady=(0, 10))
        status_label = tk.Label(
            panel,
            textvariable=status_var,
            bg="#182332",
            fg="#cbd8ed",
            wraplength=440,
            justify="left",
            font=("Segoe UI", 9),
        )
        status_label.pack(anchor="w", pady=(0, 8))
        tk.Checkbutton(
            panel,
            text="Xatolik diagnostikasini Cloud'ga yuborishga roziman",
            variable=diagnostics_consent_var,
            bg="#182332",
            fg="#dce6f6",
            activebackground="#182332",
            activeforeground="#ffffff",
            selectcolor="#111c2a",
            wraplength=440,
            justify="left",
        ).pack(anchor="w", pady=(0, 12))

        def set_busy(busy: bool) -> None:
            for button in action_buttons:
                button.configure(state="disabled" if busy else "normal")

        def complete(message: str, success: bool) -> None:
            if not dialog.winfo_exists():
                return
            set_busy(False)
            status_var.set(message)
            status_label.configure(fg="#45d6a0" if success else "#ff9b9b")
            password_var.set("")

        def connect() -> None:
            base_url = CloudConnector.discover_base_url()
            email = email_var.get().strip()
            password = password_var.get()
            diagnostics_upload_consent = diagnostics_consent_var.get()

            def worker() -> None:
                try:
                    if password:
                        result = CloudConnector.login(base_url, email, password)
                        access_token = str(result["access_token"])
                        self.cloud_session_store.save_token(access_token)
                    else:
                        access_token = self.cloud_session_store.load_token() or ""
                        if not access_token:
                            raise CloudConnectorError("Avval email va parol bilan tizimga kiring.")
                    connector = CloudConnector(CloudConfig(base_url, access_token))
                    device_id = self.cloud_session_store.load_or_create_device_id()
                    connector.register_device(
                        device_id,
                        desktop_capabilities(
                            premiere_bridge_active=self.premiere_bridge is not None
                        ),
                    )
                    connector.heartbeat(device_id, "ready")
                    self.cloud_session_store.save_settings(
                        {
                            "base_url": base_url,
                            "device_id": device_id,
                            "diagnostics_upload_consent": diagnostics_upload_consent,
                        }
                    )
                    self._flush_diagnostic_queue(base_url, access_token)
                    message = "Ulandi. Qurilma hisobingizga ro'yxatdan o'tdi."
                    success = True
                except (CloudConnectorError, TokenStoreError, OSError, ValueError) as exc:
                    message, success = str(exc), False
                self.root.after(0, lambda: complete(message, success))

            status_var.set("Cloud bilan xavfsiz ulanish tekshirilmoqda...")
            set_busy(True)
            threading.Thread(target=worker, name="studio-cloud-login", daemon=True).start()

        def disconnect() -> None:
            def worker() -> None:
                try:
                    access_token = self.cloud_session_store.load_token()
                    settings = self.cloud_session_store.load_settings()
                    logout_url = str(settings.get("base_url") or CloudConnector.discover_base_url())
                    if access_token and logout_url:
                        CloudConnector(CloudConfig(logout_url, access_token)).logout()
                    self.cloud_session_store.clear_token()
                    message = "Cloud sessiyasi bekor qilindi va lokal token tozalandi."
                    success = True
                except (CloudConnectorError, TokenStoreError, OSError, ValueError) as exc:
                    message, success = f"Chiqish bajarilmadi: {exc}", False
                self.root.after(0, lambda: complete(message, success))

            status_var.set("Cloud sessiyasi bekor qilinmoqda...")
            set_busy(True)
            threading.Thread(target=worker, name="studio-cloud-logout", daemon=True).start()

        actions = tk.Frame(panel, bg="#182332")
        actions.pack(fill="x")
        action_buttons: list[ttk.Button] = []
        login_button = ttk.Button(actions, text="Kirish / ulanish", command=connect)
        login_button.pack(side="left")
        action_buttons.append(login_button)
        logout_button = ttk.Button(actions, text="Chiqish", command=disconnect)
        logout_button.pack(side="left", padx=(8, 0))
        action_buttons.append(logout_button)
        ttk.Button(actions, text="Yopish", command=dialog.destroy).pack(side="right")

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
        profile_status = {
            "wedding_cinematic": "Jarayonda",
            "event_documentary": "Qisman ishlaydi",
            "commercial_brand": "Jarayonda",
            "product_showcase": "Qisman ishlaydi",
            "social_reels": "Jarayonda",
            "automotive_dynamic": "Jarayonda",
            "custom_flexible": "Qisman ishlaydi",
            "motion_design": "Jarayonda",
        }
        for profile in self.profile_catalog.profiles.values():
            availability = profile_status.get(profile.profile_id, "Jarayonda")
            label = f"{profile.name}  |  {availability}"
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
        description = tk.StringVar(
            value=(
                f"{profile_status.get(default_profile.profile_id, 'Jarayonda')}: "
                f"{default_profile.description}"
            )
        )
        ttk.Label(frame, textvariable=description, style="Muted.TLabel", wraplength=360).pack(
            anchor="w", pady=(0, 14)
        )

        def update_description(_event: object = None) -> None:
            selected = profile_by_label.get(profile_choice.get())
            if selected is not None:
                description.set(
                    f"{profile_status.get(selected.profile_id, 'Jarayonda')}: "
                    f"{selected.description}"
                )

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
                self._report_safe_diagnostic("PROJECT_CREATE_FAILED", "project_create", exc)
                messagebox.showerror(
                    "Loyiha yaratilmadi",
                    f"{exc}\n\nCloud hisobiga ulangan bo‘lsangiz, xavfsiz texnik xabar Admin markaziga yuboriladi.",
                    parent=dialog,
                )
                return
            self.active_profile_id = selected_profile.profile_id
            self.active_project_path = folder
            self.active_project_payload = dict(payload)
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
        self.active_project_path = folder
        self.active_project_payload = dict(payload)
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
        """Select the original media folder and generate its index automatically."""
        if self.active_project_path is None or self.active_project_payload is None:
            messagebox.showwarning(
                "Avval loyiha oching",
                "Media papkasini biriktirishdan oldin yangi loyiha yarating yoki mavjud loyihani oching.",
                parent=self.root,
            )
            return
        selected = filedialog.askdirectory(
            parent=self.root,
            title="Original foto, video va audio joylashgan papkani tanlang",
            initialdir=str(self.policy.sources[0]) if self.policy.sources else str(Path.home()),
            mustexist=True,
        )
        if not selected:
            return
        try:
            source_root = Path(selected).resolve(strict=True)
            # The user explicitly selected this original-media folder. Add it
            # as a read-only SOURCE root without requiring manual YAML editing.
            self.policy = self.policy.with_source_root(source_root)
            if self.policy.role_of(source_root) is not PathRole.SOURCE:
                raise ValueError("Tanlangan papka SOURCE sifatida himoyalanmadi.")
            index_dir = self.active_project_path / "media-indexes"
            index_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            index_path = index_dir / f"media-index-{stamp}.json"
            if self.policy.tools_dir is not None:
                counts = create_media_index(
                    source_root,
                    index_path,
                    self.policy,
                    config=self.config,
                    runner=run_tool,
                    pinned_loader=load_pinned_tools,
                )
            else:
                counts = create_media_index(source_root, index_path, self.policy)
            payload = _read_media_index(index_path, self.policy)
        except (OSError, ValueError, WeddingEditorError) as exc:
            messagebox.showerror("Media papkasi tahlil qilinmadi", str(exc), parent=self.root)
            self._report_safe_diagnostic("MEDIA_INDEX_FAILED", "media_index", exc)
            return

        files = payload["files"]
        assert isinstance(files, list)
        # Re-pair Bridge to the newly selected source root. Never retain a stale
        # source boundary when a tester switches projects or media folders.
        if self.premiere_bridge is not None:
            self.premiere_bridge.stop()
            self.premiere_bridge = None
            self.bridge_button.configure(state="normal")
        choices = build_video_choices(files)
        self.media_index_path = index_path
        self.active_source_root = source_root
        self.render_job_manifest_path = None
        self.render_job_button.configure(state="disabled")
        self.auto_xml_path = None
        self.send_premiere_button.configure(state="disabled")
        self.video_choice_by_label = choices
        self.video_combo.configure(values=list(choices))
        if choices:
            self.video_combo.current(0)
        else:
            self.video_combo.set("Video fayl topilmadi")
        self.preview_path = None
        self.preview_status.configure(text="Eksport hali bajarilmagan.")
        self.media_status.configure(
            text=(
                f"Avtomatik indeks tayyor: {counts['total']} fayl | "
                f"{counts['videos']} video | {counts['photos']} rasm | "
                f"{counts['audio']} audio"
            )
        )
        # The local Bridge starts as soon as the tester selects original media.
        # Its pairing token remains local and is copied to the clipboard.
        self.start_premiere_bridge()
        messagebox.showinfo(
            "Media papkasi tayyor",
            f"{counts['total']} ta media fayl topildi.\n"
            f"Video: {counts['videos']} | Rasm: {counts['photos']} | Audio: {counts['audio']}\n"
            f"Indeks: {index_path}\n\n"
            "Original fayllar o‘zgartirilmadi va Cloud’ga yuklanmadi.\n"
            "Premiere Bridge avtomatik ishga tushirildi; pairing token clipboard’ga nusxalandi.",
            parent=self.root,
        )
        if counts["videos"] > 0:
            self.start_ai_core_montage()

    def start_ai_core_montage(self) -> None:
        """Run the local desktop pipeline through AI Core and stop at its review gate."""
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
        # Selecting the original media folder is the user's explicit consent
        # for local, read-only analysis. No source files are modified.
        self.render_job_manifest_path = None
        self.render_job_button.configure(state="disabled")
        self.auto_xml_path = None
        self.send_premiere_button.configure(state="disabled")
        self.ai_core_resume_plan = None
        self.ai_core_resume_checkpoint = None
        self.ai_core_resume_button.configure(state="disabled")
        self.ai_core_cancel_event = threading.Event()
        self.auto_running = True
        self.auto_button.configure(state="disabled")
        self.ai_core_cancel_button.configure(state="normal")
        self.ai_core_cancel_button.pack(
            fill="x", padx=14, pady=(0, 5), before=self.render_job_button
        )
        self.preview_status.configure(
            text=(
                f"AI Core tahlili boshlandi: {video_count} ta video. "
                "Jarayon fon rejimida ishlaydi..."
            )
        )
        self.auto_thread = threading.Thread(
            target=self._ai_core_worker,
            args=(
                self.media_index_path,
                self.config,
                self.policy,
                self.active_profile_id,
                self.ai_core_results,
                self.ai_core_cancel_event,
            ),
            name="studio-ai-core-desktop",
            daemon=False,
        )
        self.auto_thread.start()
        self.root.after(200, self._poll_ai_core_result)

    def cancel_ai_core_montage(self) -> None:
        """Request cooperative cancellation at the next safe AI Core stage boundary."""
        if not self.auto_running:
            return
        self.ai_core_cancel_event.set()
        self.ai_core_cancel_button.configure(state="disabled")
        self.preview_status.configure(
            text=(
                "Bekor qilish so'rovi yuborildi. AI Core joriy xavfsiz bosqich "
                "tugagach to'xtaydi..."
            )
        )

    def resume_ai_core_montage(self) -> None:
        """Require an explicit user decision before resuming export preparation."""
        plan = self.ai_core_resume_plan
        checkpoint = self.ai_core_resume_checkpoint
        if self.auto_running or plan is None or checkpoint is None:
            return
        approved = messagebox.askyesno(
            "AI Core: ko'rib chiqish",
            "Tahlil natijalari va Premiere paketini ko'rib chiqdingizmi?\n\n"
            "Tasdiqlasangiz AI Core checkpoint'dan davom etadi va faqat eksportga "
            "tayyorlash metama'lumotlarini yaratadi. Render va Premiere import "
            "alohida tasdiq talab qiladi.",
            parent=self.root,
        )
        if not approved:
            return
        self.ai_core_cancel_event = threading.Event()
        self.auto_running = True
        self.auto_button.configure(state="disabled")
        self.ai_core_resume_button.configure(state="disabled")
        self.ai_core_resume_button.pack_forget()
        self.ai_core_cancel_button.configure(state="normal")
        self.ai_core_cancel_button.pack(
            fill="x", padx=14, pady=(0, 5), before=self.render_job_button
        )
        self.preview_status.configure(text="AI Core tekshirilgan checkpoint'dan davom etmoqda...")
        self.auto_thread = threading.Thread(
            target=self._ai_core_resume_worker,
            args=(
                plan,
                checkpoint,
                self.ai_core_results,
                self.ai_core_cancel_event,
            ),
            name="studio-ai-core-resume",
            daemon=False,
        )
        self.auto_thread.start()
        self.root.after(200, self._poll_ai_core_result)

    @staticmethod
    def _read_ai_core_report(
        plan: DesktopPipelinePlan,
        checkpoint: JobCheckpoint,
    ) -> dict[str, object]:
        workspace = plan.policy.output_root / "jobs" / str(plan.request.job_id)
        report_path = workspace / "auto_report.json"
        report: dict[str, object] = {}
        if report_path.is_file() and not report_path.is_symlink():
            loaded = json.loads(report_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise ValueError("AI Core auto_report.json must contain an object.")
            report = loaded
        report["_ai_core_state"] = checkpoint.job_state.value
        report["_ai_core_checkpoint"] = checkpoint
        report["_ai_core_plan"] = plan
        report["_ai_core_workspace"] = str(workspace)
        return report

    @staticmethod
    def _ai_core_worker(
        index_path: Path,
        config: AppConfig,
        policy: ProtectionPolicy,
        profile_id: str,
        results: queue.Queue[tuple[bool, dict[str, object] | Exception]],
        cancellation: threading.Event,
    ) -> None:
        try:
            plan = build_desktop_pipeline_plan(
                index_path,
                config=config,
                policy=policy,
                profile_id=profile_id,
            )
            checkpoint = run_desktop_pipeline_job(
                plan,
                cancellation_requested=cancellation.is_set,
            )
            results.put((True, WeddingEditorWindow._read_ai_core_report(plan, checkpoint)))
        except Exception as exc:
            results.put((False, exc))

    @staticmethod
    def _ai_core_resume_worker(
        plan: DesktopPipelinePlan,
        checkpoint: JobCheckpoint,
        results: queue.Queue[tuple[bool, dict[str, object] | Exception]],
        cancellation: threading.Event,
    ) -> None:
        try:
            resumed = run_desktop_pipeline_job(
                plan,
                approval_granted=lambda _checkpoint: True,
                cancellation_requested=cancellation.is_set,
                resume_from=checkpoint,
            )
            results.put((True, WeddingEditorWindow._read_ai_core_report(plan, resumed)))
        except Exception as exc:
            results.put((False, exc))

    def _poll_ai_core_result(self) -> None:
        try:
            succeeded, result = self.ai_core_results.get_nowait()
        except queue.Empty:
            if self.auto_running:
                self.root.after(250, self._poll_ai_core_result)
            return
        self.auto_running = False
        self.auto_thread = None
        self.auto_button.configure(state="normal")
        self.ai_core_cancel_button.configure(state="disabled")
        self.ai_core_cancel_button.pack_forget()
        if not succeeded:
            self.preview_status.configure(text=f"AI Core bajarilmadi: {result}")
            return
        assert isinstance(result, dict)
        state = result.get("_ai_core_state")
        if state == JobState.WAITING_FOR_USER.value:
            plan = result.get("_ai_core_plan")
            checkpoint = result.get("_ai_core_checkpoint")
            if not isinstance(plan, DesktopPipelinePlan) or not isinstance(
                checkpoint, JobCheckpoint
            ):
                self.preview_status.configure(
                    text="AI Core review checkpoint ma'lumotlari yaroqsiz."
                )
                return
            self.ai_core_resume_plan = plan
            self.ai_core_resume_checkpoint = checkpoint
            self.auto_button.configure(state="disabled")
            self.ai_core_resume_button.configure(state="normal")
            self.ai_core_resume_button.pack(
                fill="x", padx=14, pady=(0, 5), before=self.render_job_button
            )
            workspace = result.get("_ai_core_workspace", "")
            self.preview_status.configure(
                text=(
                    "AI CORE: WAITING_FOR_USER | Tahlil yakunlandi. Eksport tayyorlash hali "
                    "boshlanmadi. Natijalarni tekshiring, so'ng ko'rib chiqishni tasdiqlang.\n"
                    f"Job workspace: {workspace}"
                )
            )
            return
        if state == JobState.CANCELLED.value:
            self.ai_core_resume_plan = None
            self.ai_core_resume_checkpoint = None
            self.ai_core_resume_button.configure(state="disabled")
            self.ai_core_resume_button.pack_forget()
            self.preview_status.configure(
                text="AI Core xavfsiz bosqich chegarasida bekor qilindi. Asl media o'zgartirilmadi."
            )
            return
        if state != JobState.COMPLETED.value:
            self.ai_core_resume_button.pack_forget()
            self.preview_status.configure(
                text=f"AI Core kutilmagan yakuniy holat qaytardi: {state}"
            )
            return
        self.ai_core_resume_plan = None
        self.ai_core_resume_checkpoint = None
        self.ai_core_resume_button.configure(state="disabled")
        self.ai_core_resume_button.pack_forget()
        clean_result = {
            key: value for key, value in result.items() if not key.startswith("_ai_core_")
        }
        self.auto_results.put((True, clean_result))
        self._poll_auto_result()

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
        self.send_premiere_button.configure(state="disabled")
        self.auto_running = True
        self.auto_button.configure(state="disabled")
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
        if not succeeded:
            if isinstance(result, BaseException):
                self._report_safe_diagnostic("AUTO_MONTAGE_FAILED", "auto_montage", result)
            self.preview_status.configure(text=f"AI montaj tayyorlanmadi: {result}")
            return
        assert isinstance(result, dict)
        self.auto_xml_path = Path(str(result["premiere_xml"]))
        raw_premiere_source_root = result.get("premiere_source_root")
        self.premiere_sequence_source_root = (
            Path(str(raw_premiere_source_root))
            if isinstance(raw_premiere_source_root, str) and raw_premiere_source_root
            else None
        )
        raw_premiere_source_roots = result.get("premiere_source_roots")
        self.premiere_sequence_source_roots = (
            [Path(str(item)) for item in raw_premiere_source_roots
             if isinstance(item, str) and item]
            if isinstance(raw_premiere_source_roots, list) else None
        )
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
        if self.render_job_manifest_path is None:
            self.preview_status.configure(
                text="Avval AI Auto Montajni yaratib, RenderJob tayyorlang."
            )
            return
        try:
            job = load_render_job_manifest(self.render_job_manifest_path, self.policy)
        except (OSError, ValueError, PermissionError, FileExistsError, WeddingEditorError) as exc:
            self.render_job_button.configure(state="disabled")
            self._report_safe_diagnostic("RENDER_PREFLIGHT_FAILED", "render_preflight", exc)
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
                self._report_safe_diagnostic("FINAL_RENDER_FAILED", "final_render", payload)
                self.preview_status.configure(text=f"Yakuniy render bajarilmadi: {payload}")
                return

    def _bridge_import_entitled(self) -> bool:
        """Return the current signed-license decision for every Bridge import path."""
        try:
            decision = _create_license_runtime().status()
            return decision.state == "active" and decision.can_start_jobs
        except Exception:
            return False

    def _show_bridge_pairing_token(self, token: str) -> None:
        """Show a selectable one-time pairing token if Windows clipboard access fails."""
        dialog = tk.Toplevel(self.root)
        dialog.title("Premiere Bridge | Pairing")
        dialog.configure(bg="#182332")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()
        tk.Label(
            dialog, text="PREMIERE BRIDGE PAIRING", bg="#182332",
            fg="#9bb2ff", font=("Segoe UI", 12, "bold")
        ).pack(anchor="w", padx=18, pady=(16, 8))
        tk.Label(
            dialog,
            text="Tokenni Premiere panelidagi Local Bridge token maydoniga kiriting. "
                 "Bu token faqat ushbu kompyuterda ishlaydi.",
            bg="#182332", fg="#cbd8ed", wraplength=440, justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 10))
        value = tk.StringVar(master=dialog, value=token)
        entry = ttk.Entry(dialog, textvariable=value, width=64, state="readonly")
        entry.pack(fill="x", padx=18, pady=(0, 12))
        entry.configure(state="normal")
        entry.selection_range(0, "end")
        entry.configure(state="readonly")

        def copy_again() -> None:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(token)
                self.preview_status.configure(text="Premiere pairing token clipboard’ga nusxalandi.")
            except tk.TclError:
                self.preview_status.configure(text="Clipboard ishlamadi. Token yuqoridagi maydonda turibdi.")

        actions = tk.Frame(dialog, bg="#182332")
        actions.pack(fill="x", padx=18, pady=(0, 16))
        ttk.Button(actions, text="Qayta nusxalash", command=copy_again).pack(side="left")
        ttk.Button(actions, text="Yopish", command=dialog.destroy).pack(side="right")

    def start_premiere_bridge(self) -> None:
        if self.premiere_bridge is not None:
            self.preview_status.configure(text="Premiere Bridge allaqachon ishlayapti.")
            return
        # Premiere is the source of truth for media context. The Bridge starts
        # without requiring a separate user-selected media folder.
        source_root = getattr(self, "active_source_root", None)
        if source_root is None:
            configured_sources = getattr(self.policy, "sources", ())
            if len(configured_sources) == 1:
                source_root = configured_sources[0]
        try:
            # Pairing is a local connection credential, not a paid license token.
            # Paid entitlement is checked separately before an XML import is queued.
            credential = BridgeCredentialStore().load_or_create()
            bridge = PremiereBridge(
                self.policy.output_root,
                source_root=source_root,
                token=credential.token,
                entitlement_check=self._bridge_import_entitled,
                inspection_handler=self._queue_premiere_inspection,
                version_handler=self._queue_premiere_version,
            )
            host, port = bridge.start()
        except (OSError, ValueError, RuntimeError) as exc:
            self._report_safe_diagnostic("PREMIERE_BRIDGE_START_FAILED", "premiere_bridge", exc)
            self.preview_status.configure(text=f"Bridge ishga tushmadi: {exc}")
            return
        self.premiere_bridge = bridge
        if getattr(self, "cloud_session_store", None) is not None:
            self._sync_cloud_device_capabilities()
        root = getattr(self, "root", None)
        copied = False
        if root is not None:
            try:
                root.clipboard_clear()
                root.clipboard_append(bridge.token)
                copied = True
            except tk.TclError:
                copied = False
        clipboard_status = (
            "Pairing token clipboard’ga nusxalandi."
            if copied
            else "Clipboard avtomatik ishlamadi. Tokenni ochilgan oynadan nusxalang."
        )
        self.preview_status.configure(
            text=f"Bridge ishlayapti: http://{host}:{port}\n{clipboard_status}"
        )
        # Always reveal the pairing token in the UI. Clipboard-only delivery was
        # too easy to miss and looked like token generation had silently stopped.
        if root is not None:
            self._show_bridge_pairing_token(bridge.token)
        self.bridge_button.configure(state="disabled")
        self.root.after(250, self._poll_premiere_inspection)

    def _queue_premiere_inspection(self, snapshot: dict[str, object]) -> None:
        """Thread-safe callback from the local HTTP Bridge."""
        try:
            self.premiere_inspection_queue.put_nowait(snapshot)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                self.premiere_inspection_queue.get_nowait()
            with contextlib.suppress(queue.Full):
                self.premiere_inspection_queue.put_nowait(snapshot)

    def _queue_premiere_version(self, snapshot: dict[str, object]) -> None:
        """Queue a manual timeline checkpoint without starting AI analysis."""
        try:
            self.premiere_version_queue.put_nowait(snapshot)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                self.premiere_version_queue.get_nowait()
            with contextlib.suppress(queue.Full):
                self.premiere_version_queue.put_nowait(snapshot)

    def _save_premiere_version(self, snapshot: dict[str, object]) -> None:
        self.current_premiere_snapshot = dict(snapshot)
        if hasattr(self, "version_history_button"):
            self.version_history_button.configure(state="normal")
        if self.config.output_root is None:
            self.preview_status.configure(
                text="Lokal versiya tarixi uchun OUTPUT papkasi sozlanmagan."
            )
            return
        try:
            result = PremiereProjectStore(
                self.config.output_root / "premiere-project-history.sqlite3"
            ).record_snapshot(snapshot)
        except PremiereProjectStoreError as exc:
            self._report_safe_diagnostic("PREMIERE_HISTORY_SAVE_FAILED", "premiere_history", exc)
            self.preview_status.configure(text=f"Timeline versiyasini saqlab bo‘lmadi: {exc}")
            return
        if result["stored"]:
            summary = result["change_summary"]
            self.preview_status.configure(
                text=(
                    f"Premiere Timeline versiyasi {result['version_number']} lokal saqlandi. "
                    f"Qo‘shildi: {summary.get('added_clips', 0)}, "
                    f"olib tashlandi: {summary.get('removed_clips', 0)}, "
                    f"o‘zgardi: {summary.get('modified_clips', 0)}."
                )
            )
        else:
            self.preview_status.configure(
                text=f"Premiere Timeline o‘zgarmagan. Joriy versiya: {result['version_number']}."
            )

    def show_premiere_version_history(self) -> None:
        """Display local versions for the currently connected Premiere sequence."""
        snapshot = self.current_premiere_snapshot
        if snapshot is None:
            messagebox.showinfo(
                "Timeline versiyalari",
                "Avval Premiere panelida faol Timeline uchun versiya saqlang yoki tahlilni boshlang.",
                parent=self.root,
            )
            return
        if self.config.output_root is None:
            messagebox.showwarning(
                "Timeline versiyalari",
                "Lokal OUTPUT papkasi sozlanmagan.",
                parent=self.root,
            )
            return
        output_root = self.config.output_root
        try:
            store = PremiereProjectStore(
                output_root / "premiere-project-history.sqlite3"
            )
            versions = store.list_versions(snapshot=snapshot, limit=100)
        except (PremiereProjectStoreError, OSError, ValueError) as exc:
            messagebox.showerror("Timeline tarixi ochilmadi", str(exc), parent=self.root)
            return

        window = tk.Toplevel(self.root)
        window.title("Studio AI | Premiere Timeline tarixi")
        window.geometry("820x480")
        window.minsize(680, 360)
        window.transient(self.root)
        panel = ttk.Frame(window, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(
            panel,
            text="FAOL PREMIERE SEQUENCE",
            style="PanelTitle.TLabel",
        ).pack(anchor="w")
        sequence = snapshot.get("sequence", {})
        sequence_name = (
            str(sequence.get("name", "Noma’lum sequence"))
            if isinstance(sequence, dict) else "Noma’lum sequence"
        )
        ttk.Label(
            panel,
            text=f"{sequence_name}  |  {len(versions)} ta lokal versiya",
            style="Muted.TLabel",
        ).pack(anchor="w", pady=(3, 12))
        columns = ("version", "created", "changes", "digest")
        tree = ttk.Treeview(panel, columns=columns, show="headings", selectmode="browse")
        tree.heading("version", text="Versiya")
        tree.heading("created", text="Saqlangan vaqt (UTC)")
        tree.heading("changes", text="O‘zgarishlar")
        tree.heading("digest", text="SHA-256")
        tree.column("version", width=78, anchor="center")
        tree.column("created", width=190)
        tree.column("changes", width=210)
        tree.column("digest", width=220)
        tree.pack(fill="both", expand=True)
        for item in versions:
            summary = item.get("change_summary", {})
            if summary.get("kind") == "initial_snapshot":
                changes = "Boshlang‘ich nusxa"
            else:
                changes = (
                    f"+{summary.get('added_clips', 0)} / "
                    f"-{summary.get('removed_clips', 0)} / "
                    f"~{summary.get('modified_clips', 0)}"
                )
            tree.insert(
                "",
                "end",
                iid=str(item["version_id"]),
                values=(
                    f"v{item['version_number']}",
                    str(item["created_at"])[:19].replace("T", " "),
                    changes,
                    str(item["content_sha256"])[:16] + "…",
                ),
            )
        detail = tk.StringVar(
            master=window,
            value=(
                "Eski versiya Premiere'da yangi Sequence sifatida import qilinadi. "
                "Asl Sequence ustidan yozilmaydi."
            ),
        )
        ttk.Label(panel, textvariable=detail, wraplength=760).pack(anchor="w", pady=(12, 8))
        actions = ttk.Frame(panel)
        actions.pack(fill="x", pady=(4, 0))
        restore_button = ttk.Button(
            actions, text="Tanlangan versiyani yangi Sequence sifatida tiklash",
            state="disabled",
        )
        restore_button.pack(side="left")

        def inspect_selected(_event: object = None) -> None:
            selected = tree.selection()
            if not selected:
                return
            restore_button.configure(state="disabled")
            try:
                record = store.get_version(selected[0])
            except (PremiereProjectStoreError, OSError, ValueError) as exc:
                detail.set(f"Versiya tekshiruvi xatosi: {exc}")
                return
            summary = record["change_summary"]
            detail.set(
                f"v{record['version_number']} | {record['created_at']} | "
                f"qo‘shildi {summary.get('added_clips')} | "
                f"olib tashlandi {summary.get('removed_clips')} | "
                f"o‘zgardi {summary.get('modified_clips')} | "
                "Snapshot yaxlitligi tekshirildi. Tiklash bazaviy klip joylashuvi va in/out nuqtalarini qaytaradi; effektlar, transitionlar, keyframe, source FPS va audio channel mapping tiklanmaydi."
            )
            restore_button.configure(state="normal")

        def restore_selected() -> None:
            selected = tree.selection()
            if not selected:
                return
            bridge = self.premiere_bridge
            if bridge is None:
                messagebox.showwarning(
                    "Premiere Bridge ulanmagan",
                    "Avval Desktop'da Bridge'ni ishga tushiring va Premiere panelini ulang.",
                    parent=window,
                )
                return
            try:
                if not self._bridge_import_entitled():
                    raise RuntimeError("Faol litsenziya bu amal uchun ruxsat bermaydi.")
                record = store.get_version(selected[0])
                saved_snapshot = record["snapshot"]
                restore_name = (
                    f"{record['sequence_name']} - Restored v{record['version_number']}"
                )[:220]
                xml_text = build_restore_xml(saved_snapshot, sequence_name=restore_name)
                source_roots = sorted({
                    str(Path(clip["media_path"]).resolve(strict=True).parent)
                    for kind in ("video_tracks", "audio_tracks")
                    for track in saved_snapshot[kind]
                    for clip in track["clips"]
                    if isinstance(clip.get("media_path"), str)
                })
                if not source_roots:
                    raise PremiereRestoreError("Versiyada tiklash uchun media yo‘q.")
                restore_dir = output_root / "premiere-restores"
                if restore_dir.is_symlink():
                    raise PremiereRestoreError("Restore papkasi symbolic link bo‘lishi mumkin emas.")
                restore_dir.mkdir(parents=True, exist_ok=True)
                restore_path = restore_dir / f"restore-{uuid.uuid4().hex}.xml"
                self.policy.assert_writable(restore_path)
                restore_path.write_text(xml_text, encoding="utf-8")
                if not messagebox.askyesno(
                    "Premiere: yangi Sequence yaratish",
                    f"v{record['version_number']} versiyasini Premiere loyihasiga "
                    "yangi Sequence sifatida import qilasizmi?\n\n"
                    "Bu bazaviy tiklash: effektlar, transitionlar, keyframe, source FPS va audio channel mapping saqlanmagan. "
                    "Speed-changed kliplar qo‘llab-quvvatlanmaydi. "
                    "Asl Sequence, loyiha va media fayllari o‘zgartirilmaydi. "
                    "Premiere panelida ikkinchi tasdiq ham so‘raladi.",
                    parent=window,
                ):
                    detail.set("Tiklash bekor qilindi. XML lokal OUTPUT ichida saqlandi.")
                    return
                command = bridge.queue_generated_xml_import(
                    str(restore_path),
                    confirmed=True,
                    source_roots=source_roots,
                )
                detail.set(
                    f"v{record['version_number']} uchun yangi Sequence importi navbatga qo‘shildi. "
                    f"Buyruq: {command['id']}. Premiere panelida importni tasdiqlang."
                )
                restore_button.configure(state="disabled")
            except (PremiereProjectStoreError, PremiereRestoreError, OSError, ValueError, RuntimeError) as exc:
                detail.set(f"Tiklash amalga oshmadi: {exc}")
                messagebox.showerror("Premiere versiyasini tiklash", str(exc), parent=window)

        restore_button.configure(command=restore_selected)
        tree.bind("<<TreeviewSelect>>", inspect_selected)
        ttk.Button(actions, text="Yopish", command=window.destroy).pack(side="right")

    def _poll_premiere_inspection(self) -> None:
        if self.premiere_bridge is None:
            return
        try:
            version_snapshot = self.premiere_version_queue.get_nowait()
        except queue.Empty:
            version_snapshot = None
        if version_snapshot is not None:
            self._save_premiere_version(version_snapshot)
        try:
            snapshot = self.premiere_inspection_queue.get_nowait()
        except queue.Empty:
            self.root.after(250, self._poll_premiere_inspection)
            return
        if self.auto_running or self.rendering:
            self._queue_premiere_inspection(snapshot)
            self.root.after(500, self._poll_premiere_inspection)
            return
        self._start_premiere_sequence_analysis(snapshot)
        self.root.after(250, self._poll_premiere_inspection)

    def _start_premiere_sequence_analysis(self, snapshot: dict[str, object]) -> None:
        if self.auto_running or self.rendering:
            return
        self.current_premiere_snapshot = dict(snapshot)
        if hasattr(self, "version_history_button"):
            self.version_history_button.configure(state="normal")
        history_note = ""
        if self.config.output_root is not None:
            try:
                history = PremiereProjectStore(
                    self.config.output_root / "premiere-project-history.sqlite3"
                ).record_snapshot(snapshot)
                if history["stored"]:
                    summary = history["change_summary"]
                    history_note = (
                        f" | lokal versiya: {history['version_number']}"
                        f" | qo‘shildi: {summary.get('added_clips', 0)}"
                        f" | olib tashlandi: {summary.get('removed_clips', 0)}"
                        f" | o‘zgardi: {summary.get('modified_clips', 0)}"
                    )
                else:
                    history_note = f" | lokal versiya o‘zgarmagan: {history['version_number']}"
            except PremiereProjectStoreError as exc:
                self._report_safe_diagnostic(
                    "PREMIERE_HISTORY_SAVE_FAILED", "premiere_history", exc
                )
                history_note = " | versiya tarixi saqlanmadi, AI tahlil davom etadi"
        self.auto_running = True
        self.auto_xml_path = None
        self.render_job_manifest_path = None
        self.send_premiere_button.configure(state="disabled")
        self.render_job_button.configure(state="disabled")
        self.auto_button.configure(state="disabled")
        self.preview_status.configure(
            text=(
                "Premiere sequence qabul qilindi. Lokal versiya tarixi tekshirildi"
                + history_note
                + ". AI tahlil boshlanmoqda..."
            )
        )
        self.auto_thread = threading.Thread(
            target=self._premiere_sequence_auto_worker,
            args=(snapshot, self.config, self.active_profile_id, self.auto_results),
            name="studio-ai-premiere-sequence-analysis",
            daemon=False,
        )
        self.auto_thread.start()
        self.root.after(250, self._poll_auto_result)

    @staticmethod
    def _premiere_sequence_auto_worker(
        snapshot: dict[str, object],
        config: AppConfig,
        profile_id: str,
        results: queue.Queue[tuple[bool, dict[str, object] | Exception]],
    ) -> None:
        try:
            index_path, policy, counts = build_premiere_media_index(snapshot, config=config)
            if counts.get("videos", 0) < 1:
                raise RuntimeError("Premiere sequence ichida tahlil qilinadigan video topilmadi.")
            report = run_auto_pipeline(
                index_path,
                config=config,
                policy=policy,
                profile_id=profile_id,
                sequence_name="Studio AI - Premiere Auto Edit",
            )
            report["premiere_ingest_counts"] = counts
            report["premiere_source"] = "active_sequence_snapshot"
            report["premiere_source_root"] = str(policy.sources[0])
            report["premiere_source_roots"] = [str(root) for root in policy.sources]
        except Exception as exc:
            results.put((False, exc))
        else:
            results.put((True, report))

    def send_to_premiere(self) -> None:
        if self.premiere_bridge is None:
            self.preview_status.configure(text="Avval Premiere Bridge'ni yoqing.")
            return
        try:
            if not self._bridge_import_entitled():
                raise RuntimeError("Faol litsenziya bu amal uchun ruxsat bermaydi.")
        except (RuntimeError, OSError, ValueError) as exc:
            messagebox.showwarning(
                "Litsenziya talab qilinadi",
                "Premiere'ga XML uzatish uchun faol, qurilmaga bog‘langan litsenziya kerak. "
                "Bridge pairing tokeni litsenziya o‘rnini bosmaydi.\n\n"
                f"Holat: {exc}",
                parent=getattr(self, "root", None),
            )
            return
        if self.auto_xml_path is not None:
            approved = messagebox.askyesno(
                "Studio AI: yangi Premiere Timeline",
                "AI montaj natijasini Premiere loyihasiga yangi sequence sifatida import qilishga ruxsat berasizmi?\n\n"
                "Mavjud sequence va original media o'zgartirilmaydi. Premiere panelida yana bir marta tasdiqlash talab qilinadi.",
                parent=getattr(self, "root", None),
            )
            if not approved:
                self.preview_status.configure(text="Premiere import bekor qilindi. AI XML output papkasida saqlandi.")
                return
            try:
                command = self.premiere_bridge.queue_generated_xml_import(
                    str(self.auto_xml_path),
                    confirmed=True,
                    source_roots=getattr(self, "premiere_sequence_source_roots", None),
                    source_root=(
                        None
                        if getattr(self, "premiere_sequence_source_roots", None)
                        else getattr(self, "premiere_sequence_source_root", None)
                    ),
                )
            except (OSError, ValueError) as exc:
                self.preview_status.configure(text=f"AI Timeline import navbatiga qo'shilmadi: {exc}")
                return
            self.preview_status.configure(
                text=(
                    "AI Timeline Premiere paneli navbatiga qo'shildi.\n"
                    f"Buyruq: {command['id']}\n"
                    "Premiere panelida importni yakuniy tasdiqlang."
                )
            )
            return
        manifest_path = filedialog.askopenfilename(
            title="Studio AI handoff.json faylini tanlang",
            initialdir=str(self.policy.output_root),
            filetypes=[
                ("Studio AI handoff manifest", "handoff.json"),
                ("JSON fayllar", "*.json"),
            ],
        )
        if not manifest_path:
            self.preview_status.configure(
                text="Handoff manifest tanlanmadi. Import bajarilmadi."
            )
            return
        try:
            receipt = self.premiere_bridge.preflight_package(manifest_path)
        except (OSError, ValueError) as exc:
            self._report_safe_diagnostic("PREMIERE_PREFLIGHT_FAILED", "premiere_preflight", exc)
            self.preview_status.configure(text=f"Handoff preflight rad etildi: {exc}")
            return

        review = (
            "Paket tekshiruvdan o'tdi.\n"
            f"Kameralar: {receipt['media_count']}\n"
            f"XML SHA-256: {receipt['xml_sha256']}\n"
            f"Receipt: {receipt['receipt_id']}\n\n"
            "Import buyrug'ini Premiere paneli navbatiga qo'shasizmi? "
            "Panelda XML import uchun yakuniy tasdiq ham so'raladi."
        )
        if not messagebox.askyesno("Premiere Bridge: paket tekshirildi", review):
            self.preview_status.configure(
                text="Preflight PASS. Import navbatga qo'shilmadi; SOURCE va loyiha o'zgarmadi."
            )
            return
        try:
            command = self.premiere_bridge.confirm_package_import(
                receipt["receipt_id"], confirmed=True
            )
        except (OSError, ValueError) as exc:
            self.preview_status.configure(text=f"Import navbatga qo'shilmadi: {exc}")
            return
        self.preview_status.configure(
            text=(
                f"Preflight PASS. Import buyrug'i navbatga qo'shildi.\n"
                f"Buyruq: {command['id']}\n"
                "Premiere panelida XML importni yakuniy tasdiqlang."
            )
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
            if isinstance(result, BaseException):
                self._report_safe_diagnostic("PREVIEW_RENDER_FAILED", "preview_render", result)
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
