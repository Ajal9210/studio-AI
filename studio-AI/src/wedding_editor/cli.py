"""Buyruq qatori interfeysi (CLI).

Phase 0 da faqat: ``version``, ``doctor``, ``config``.
Keyingi bosqichlarda: ``analyze``, ``plan``, ``export``, ``run``.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from . import __version__
from .analysis import params_from_config, run_scene_detection
from .analysis.edl_builder import build_edl
from .analysis.shots_io import SHOTS_SCHEMA, ShotsDocument
from .analysis.edit_preservation import SequenceSnapshot
from .analysis.text_engine import SupportedLanguage
from .automation import export_project_timeline, run_auto_pipeline
from .core.audit import AUDIT_RELATIVE, AuditLog, verify_chain
from .core.config import AppConfig, load_config
from .core.creative_memory import (
    load_creative_memory,
    save_creative_memory,
)
from .core.errors import AuditIntegrityError, ConfigError, WeddingEditorError
from .core.ingest import write_media_index
from .core.logging import setup_logging
from .core.manifest import ManifestSession, latest_run_dir, new_run_dir, verify_run
from .core.models import EDLSchema
from .core.policy import PathRole, ProtectionPolicy, build_policy
from .core.runtime_guard import install_runtime_audit_hook
from .core.safe_io import SafeWriter
from .core.timeline_models import TimelineProject
from .doctor import Check, has_failures, run_doctor
from .licensing import (
    DEFAULT_CLOUD_URL,
    activate_cloud_license,
    clear_cloud_license,
    evaluate_local_license,
    get_or_create_device_id,
    install_local_license,
)
from .orchestration import resume_auto_job, run_orchestrated_auto
from .premiere_bridge import PremiereBridge, default_bridge_dir
from .render import RenderJob, RenderManager, execute_render_job
from .updater import UpdateError, build_update_manager, read_signed_manifest

app = typer.Typer(
    name="studio-ai",
    help="Studio AI: universal video-production workflow and Premiere Pro integration.",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()
err_console = Console(stderr=True)

_STATUS_STYLE = {"ok": "green", "warn": "yellow", "fail": "red"}
# ASCII belgilar — Windows konsoli (cp1251) unicode ikonkalarni chop eta olmaydi.
_STATUS_ICON = {"ok": "OK", "warn": "!", "fail": "X"}


def _force_utf8_streams() -> None:
    """Windows konsolida unicode matn (ismlar, apostroflar) buzilmasin."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(OSError, ValueError):
            reconfigure(encoding="utf-8", errors="replace")


def _render_checks(checks: list[Check]) -> None:
    table = Table(title="Muhit diagnostikasi", show_lines=False, header_style="bold")
    table.add_column("Holat", width=6, justify="center")
    table.add_column("Tekshiruv", style="bold")
    table.add_column("Natija", overflow="fold")
    for check in checks:
        style = _STATUS_STYLE[check.status]
        icon = _STATUS_ICON[check.status]
        many = check.detail if check.hint is None else f"{check.detail}\n[dim]{check.hint}[/dim]"
        table.add_row(f"[{style}]{icon}[/{style}]", check.name, many)
    console.print(table)


@app.command()
def version() -> None:
    """Dastur versiyasini ko'rsatadi."""
    console.print(f"Studio AI [bold]{__version__}[/bold]")


@app.command()
def doctor(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="YAML konfiguratsiya fayli."),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Batafsil log.")] = False,
) -> None:
    """Muhitni tekshiradi (Python, FFmpeg, kutubxonalar, Premiere, disk)."""
    setup_logging("DEBUG" if verbose else "INFO")
    try:
        cfg = load_config(config)
    except WeddingEditorError as exc:
        err_console.print(f"[red]Konfiguratsiya xatosi:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    checks = run_doctor(cfg)
    _render_checks(checks)

    failures = [c for c in checks if c.status == "fail"]
    warnings = [c for c in checks if c.status == "warn"]

    if has_failures(checks):
        err_console.print(
            f"\n[red]{len(failures)} ta jiddiy muammo[/red] — davom etishdan oldin tuzatish kerak."
        )
        raise typer.Exit(code=1)
    if warnings:
        console.print(f"\n[yellow]{len(warnings)} ta ogohlantirish[/yellow] — ishlash mumkin.")
    else:
        console.print("\n[green]Hammasi joyida.[/green]")


@app.command()
def config(
    path: Annotated[
        Path | None,
        typer.Option("--path", "-p", help="YAML konfiguratsiya fayli."),
    ] = None,
) -> None:
    """Amaldagi (default + YAML) konfiguratsiyani JSON ko'rinishida chiqaradi."""
    try:
        cfg = load_config(path)
    except WeddingEditorError as exc:
        err_console.print(f"[red]Konfiguratsiya xatosi:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    console.print_json(data=cfg.model_dump(mode="json"))


def _load_config_or_exit(path: Path | None) -> AppConfig:
    """Konfiguratsiyani yuklaydi; xato bo'lsa foydalanuvchiga xabar berib chiqadi."""
    try:
        return load_config(path)
    except WeddingEditorError as exc:
        err_console.print(f"[red]Konfiguratsiya xatosi:[/red] {exc}")
        raise typer.Exit(code=2) from exc


def _build_policy_or_exit(cfg: AppConfig) -> ProtectionPolicy:
    """Himoya siyosatini quradi; sozlama yetarli bo'lmasa exit 2."""
    if cfg.output_root is None:
        err_console.print(
            "[red]Himoya siyosati:[/red] `output_root` sozlanmagan. "
            "Natijalar uchun alohida papka ko'rsating."
        )
        raise typer.Exit(code=2)
    tools = cfg.ffmpeg_dir if cfg.ffmpeg_dir.is_dir() else None
    try:
        policy = build_policy(
            sources=cfg.source_roots,
            output_root=cfg.output_root,
            tools_dir=tools,
        )
        install_runtime_audit_hook(policy)
        return policy
    except WeddingEditorError as exc:
        err_console.print(f"[red]Himoya siyosati:[/red] {exc}")
        raise typer.Exit(code=2) from exc


def _iter_source_files(policy: ProtectionPolicy) -> tuple[Path, ...]:
    """Manba ildizlaridagi barcha fayllarni deterministik tartibda yig'adi.

    Faqat o'qish — hech narsa yozilmaydi. ``rglob`` ichidagi symlink tashqariga
    chiqsa, ``ManifestSession`` buni rad etadi (fail-closed).
    """
    files: list[Path] = []
    for source in policy.sources:
        files.extend(sorted(path for path in source.rglob("*") if path.is_file()))
    return tuple(files)


def _claim_run_dir(output_root: Path) -> SafeWriter:
    """Yangi ``run-*`` papkasini atomar egallaydi (mavjudini hech qachon bosmaydi)."""
    for _ in range(5):
        writer = SafeWriter(new_run_dir(output_root))
        try:
            writer.ensure_root(fresh=True)
        except FileExistsError:
            continue
        return writer
    err_console.print("[red]Run papkasini yaratib bo'lmadi:[/red] nom to'qnashuvi.")
    raise typer.Exit(code=2)


_ConfigOption = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="YAML konfiguratsiya fayli."),
]


ingest_app = typer.Typer(
    name="ingest",
    help="Mavjud FFprobe inventaridan xavfsiz media indeksini yaratish.",
    no_args_is_help=True,
)
app.add_typer(ingest_app, name="ingest")


@ingest_app.command("build")
def ingest_build(
    inventory: Annotated[
        Path,
        typer.Option(
            "--inventory",
            "-i",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Avval yaratilgan FFprobe JSON inventari.",
        ),
    ],
    config: _ConfigOption = None,
) -> None:
    """Mavjud inventardan media_index.json yaratadi; manba kontenti o'qilmaydi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for index in range(1, 6):
        suffix = "" if index == 1 else f"-{index}"
        writer = SafeWriter(policy.output_root / f"ingest-{stamp}{suffix}")
        try:
            writer.ensure_root(fresh=True)
        except FileExistsError:
            continue
        break
    else:
        err_console.print("[red]Ingest papkasini yaratib bo'lmadi:[/red] nom to'qnashuvi.")
        raise typer.Exit(code=2)

    try:
        payload = write_media_index(inventory, policy, writer)
    except WeddingEditorError as exc:
        err_console.print(f"[red]Ingest xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Index: [bold]{writer.root / 'media_index.json'}[/bold]", soft_wrap=True)
    console.print(f"Media: {payload['files_indexed']} ta fayl ro'yxatga olindi.")
    console.print("SHA-256: bu bosqichda hisoblanmadi (metadata-only, Premiere'ga yengil).")


protect_app = typer.Typer(
    name="protect",
    help="Manba himoyasi: siyosat holati, SHA-256 manifest va tekshiruv.",
    no_args_is_help=True,
)
app.add_typer(protect_app, name="protect")


@protect_app.command("status")
def protect_status(config: _ConfigOption = None) -> None:
    """Himoya siyosatini ko'rsatadi (manba/output rollari va id)."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)

    # Ataylab jadval emas: uzun Windows yo'llari jadvalda bo'linib ketadi va
    # foydalanuvchi yo'lni nusxalab ololmaydi.
    console.print("[bold]Himoya siyosati[/bold]")
    if cfg.source_roots:
        for source in cfg.source_roots:
            console.print(f"  Manba: {source}", soft_wrap=True)
    else:
        console.print("  Manba: [yellow]ko'rsatilmagan[/yellow]")
    console.print(f"  Output: {policy.output_root}", soft_wrap=True)
    if policy.tools_dir is not None:
        console.print(f"  Tools: {policy.tools_dir}", soft_wrap=True)
    console.print(
        f"policy id={policy.policy_id} ({len(policy.sources)} manba)",
        soft_wrap=True,
    )


@protect_app.command("manifest")
def protect_manifest(config: _ConfigOption = None) -> None:
    """Yangi run papkasini yaratib, manba fayllarning SHA-256 manifestini yozadi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    paths = _iter_source_files(policy)
    if not paths:
        err_console.print("[yellow]Ogohlantirish:[/yellow] manba fayllari topilmadi.")

    writer = _claim_run_dir(policy.output_root)
    audit = AuditLog(writer, policy_id=policy.policy_id, actor="cli.manifest")
    audit.record("run.start", meta={"sources": len(policy.sources), "files": len(paths)})

    session = ManifestSession(policy=policy, writer=writer, paths=paths)
    try:
        manifest = session.begin()
    except WeddingEditorError as exc:
        audit.record("manifest.begin", result="error", meta={"error": exc.message})
        err_console.print(f"[red]Manifest xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    audit.record("manifest.begin", meta={"count": len(manifest)})
    console.print(f"Run: [bold]{writer.root}[/bold]", soft_wrap=True)
    console.print(f"Manifest: {len(manifest)} fayl hashi yozildi.")
    console.print(f"Audit: {AUDIT_RELATIVE}")


@protect_app.command("verify")
def protect_verify(config: _ConfigOption = None) -> None:
    """Eng yangi run manifestini hozirgi manba bilan solishtiradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)

    run = latest_run_dir(policy.output_root)
    if run is None:
        err_console.print(
            "[red]Tekshirish uchun run topilmadi.[/red] Avval `protect manifest` ni ishlating."
        )
        raise typer.Exit(code=2)

    writer = SafeWriter(run)
    try:
        audit = AuditLog(writer, policy_id=policy.policy_id, actor="cli.verify")
    except AuditIntegrityError as exc:
        console.print(f"[red]Audit zanjiri buzilgan[/red] — {exc.message}")
        raise typer.Exit(code=1) from exc

    try:
        diff = verify_run(run)
    except WeddingEditorError as exc:
        err_console.print(f"[red]Tekshiruv xatosi:[/red] {exc}")
        raise typer.Exit(code=2) from exc

    audit.record("manifest.verify", result="ok" if diff.is_clean else "changed")
    if diff.is_clean:
        console.print(f"[green]Manba o'zgarmagan[/green] ({run.name})")
        return
    console.print(f"[red]{diff.describe()}[/red]")
    raise typer.Exit(code=1)


@protect_app.command("audit-verify")
def protect_audit_verify(config: _ConfigOption = None) -> None:
    """Audit log hash-zanjirini boshidan oxirigacha tekshiradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)

    run = latest_run_dir(policy.output_root)
    if run is None:
        err_console.print(
            "[red]Tekshirish uchun run topilmadi.[/red] Avval `protect manifest` ni ishlating."
        )
        raise typer.Exit(code=2)

    try:
        report = verify_chain(run / AUDIT_RELATIVE)
    except ConfigError as exc:
        err_console.print(f"[red]Audit topilmadi:[/red] {exc.message}")
        raise typer.Exit(code=2) from exc
    except AuditIntegrityError as exc:
        console.print(f"[red]Audit zanjiri buzilgan[/red] — {exc.message}")
        raise typer.Exit(code=1) from exc

    console.print(f"[green]Audit zanjiri buzilmagan[/green] ({report.entries} yozuv, {run.name})")


analysis_app = typer.Typer(
    name="analysis",
    help="Indekslangan video fayllarida sahna chegaralarini aniqlash.",
    no_args_is_help=True,
)
app.add_typer(analysis_app, name="analysis")


@analysis_app.command("detect")
def analysis_detect(
    index: Annotated[
        Path,
        typer.Option(
            "--index",
            "-i",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Avval yaratilgan wedding-media-index/1 JSON fayli.",
        ),
    ],
    config: _ConfigOption = None,
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Sinov uchun kliplar soni.")
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Faqat indeksni tekshiradi, hech narsa yozmaydi.")
    ] = False,
) -> None:
    """Sahna deteksiyasi. Haqiqiy tahlil alohida ishga tushiriladi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    if dry_run:
        import json

        try:
            payload = json.loads(index.read_text(encoding="utf-8"))
            records = [
                item
                for item in payload.get("files", [])
                if isinstance(item, dict)
                and str(item.get("extension", "")).casefold()
                in {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts"}
            ]
        except (OSError, json.JSONDecodeError, AttributeError) as exc:
            err_console.print(f"[red]Index xatosi:[/red] {exc}")
            raise typer.Exit(code=2) from exc
        if limit is not None:
            records = records[:limit]
        console.print(f"DRY-RUN: {len(records)} ta video indeksdan tanlandi.")
        console.print("Media ochilmadi, hash hisoblanmadi, hech qanday fayl yozilmadi.")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    writer = SafeWriter(policy.output_root / f"analysis-{stamp}")
    try:
        writer.ensure_root(fresh=True)
        result = run_scene_detection(
            index,
            policy=policy,
            writer=writer,
            params=params_from_config(cfg.analysis),
            limit=limit,
        )
    except FileExistsError as exc:
        err_console.print(f"[red]Run papkasi band:[/red] {exc}")
        raise typer.Exit(code=2) from exc
    except WeddingEditorError as exc:
        err_console.print(f"[red]Scene Detection xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Run: [bold]{writer.root}[/bold]", soft_wrap=True)
    console.print(f"Yakunlandi: {result['completed']}/{result['requested']}")
    console.print(f"Xatolar: {len(result['failed'])}")


edl_app = typer.Typer(
    name="edl",
    help="Tekshirilgan shots.json faylidan EDL v2 montaj rejasini yaratish.",
    no_args_is_help=True,
)
app.add_typer(edl_app, name="edl")


@edl_app.command("build")
def edl_build(
    shots: Annotated[
        Path,
        typer.Option(
            "--shots",
            "-s",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Scene Detection yaratgan birlashtirilgan shots.json fayli.",
        ),
    ],
    config: _ConfigOption = None,
) -> None:
    """shots.json dan EDL v2 yaratadi; manba media fayllariga tegmaydi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    shots_path = shots.resolve()
    if policy.role_of(shots_path) not in {PathRole.SOURCE, PathRole.OUTPUT}:
        err_console.print(
            "[red]Shots fayli tasdiqlangan manba yoki output papkada bo'lishi kerak.[/red]"
        )
        raise typer.Exit(code=2)

    try:
        payload = json.loads(shots_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("schema") != SHOTS_SCHEMA:
            raise ValueError(f"Kutilgan shots schema: {SHOTS_SCHEMA}")
        raw_documents = payload.get("media")
        if not isinstance(raw_documents, list) or not raw_documents:
            raise ValueError("shots.json ichida bo'sh bo'lmagan 'media' ro'yxati bo'lishi kerak.")
        if payload.get("media_count") != len(raw_documents):
            raise ValueError("media_count qiymati media ro'yxati uzunligiga mos emas.")
        documents = tuple(ShotsDocument.model_validate(item) for item in raw_documents)
        sequence = EDLSchema(
            sequence_fps_num=cfg.export.sequence_fps_num,
            sequence_fps_den=cfg.export.sequence_fps_den,
            width=cfg.export.width,
            height=cfg.export.height,
            audio_rate=cfg.export.audio_rate,
        )
        edl = build_edl(documents, sequence=sequence)
    except (OSError, json.JSONDecodeError, ValidationError, ValueError, TypeError) as exc:
        err_console.print(f"[red]EDL build xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    except WeddingEditorError as exc:
        err_console.print(f"[red]EDL build xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for index in range(1, 6):
        suffix = "" if index == 1 else f"-{index}"
        writer = SafeWriter(policy.output_root / f"edl-{stamp}{suffix}")
        try:
            writer.ensure_root(fresh=True)
        except FileExistsError:
            continue
        break
    else:
        err_console.print("[red]EDL output papkasini yaratib bo'lmadi:[/red] nom to'qnashuvi.")
        raise typer.Exit(code=2)

    try:
        output_path = writer.write_json("edl.json", edl.model_dump(mode="json"))
    except WeddingEditorError as exc:
        err_console.print(f"[red]EDL yozish xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(f"EDL: [bold]{output_path}[/bold]", soft_wrap=True)
    console.print(f"Sahnalar: {len(edl.items)} ta")
    console.print(f"Timeline: {edl.total_frames} kadr, {edl.duration_seconds:.3f} soniya")
    console.print(
        f"Sequence: {sequence.sequence_fps_num}/{sequence.sequence_fps_den} FPS, "
        f"{sequence.width}x{sequence.height}"
    )
    console.print("Manba media fayllari o'qilmadi va o'zgartirilmadi.")


@app.command("auto")
def auto_edit(
    index: Annotated[
        Path,
        typer.Option(
            "--index",
            "-i",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Tayyor wedding-media-index/1 JSON fayli.",
        ),
    ],
    config: _ConfigOption = None,
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Ixtiyoriy sinov cheklovi: video soni.")
    ] = None,
    sequence_name: Annotated[
        str, typer.Option("--sequence-name", help="Premiere sequence nomi.")
    ] = "AI Editor Auto Edit",
    enforce_license: Annotated[
        bool,
        typer.Option(
            "--enforce-license",
            help="Lokal imzolangan litsenziyani majburiy tekshirish.",
        ),
    ] = False,
) -> None:
    """Bitta buyruqda media tahlili, EDL va Premiere XML tayyorlaydi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    if enforce_license or os.environ.get("STUDIO_AI_ENFORCE_LICENSE") == "1":
        decision = evaluate_local_license()
        if not decision.can_start_jobs:
            err_console.print(
                f"[red]Litsenziya ruxsati yo'q:[/red] {decision.state} ({decision.reason})"
            )
            raise typer.Exit(code=1)
    try:
        report = run_auto_pipeline(
            index, config=cfg, policy=policy, limit=limit, sequence_name=sequence_name
        )
    except WeddingEditorError as exc:
        err_console.print(f"[red]Avtomatik montaj tayyorlanmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Avtomatik montaj paketi tayyor.[/green]")
    console.print(f"Videolar: {report['source_files']}")
    console.print(f"Sahnalar: {report['shots']}")
    console.print(f"Timeline elementlari: {report['timeline_items']}")
    console.print(f"Davomiyligi: {report['duration_seconds']:.2f} soniya")
    console.print(f"Premiere XML: [bold]{report['premiere_xml']}[/bold]", soft_wrap=True)
    console.print(f"Hisobot: {Path(report['premiere_xml']).parent / 'auto_report.json'}")
    console.print("Asl media o'zgartirilmadi. Premiere loyihasi ochilmadi yoki tahrirlanmadi.")


@app.command("bridge")
def premiere_bridge(
    config: _ConfigOption = None,
    port: Annotated[int, typer.Option("--port", min=1024, max=65535)] = 8765,
) -> None:
    """Premiere CEP panel uchun faqat localhost'da Bridge serverni ishga tushiradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    bridge = PremiereBridge(policy.output_root, bridge_dir=default_bridge_dir())
    try:
        host, actual_port = bridge.start(port=port)
    except OSError as exc:
        err_console.print(f"[red]Premiere Bridge ishga tushmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]AI Editor Premiere Bridge ishlayapti.[/green]")
    console.print(f"Manzil: http://{host}:{actual_port}")
    console.print(f"Token: [bold]{bridge.token}[/bold]")
    console.print("Premiere panelida tokenni kiriting. XML import alohida tasdiq talab qiladi.")
    console.print("To'xtatish uchun Ctrl+C bosing.")
    try:
        while True:
            import time

            time.sleep(1)
    except KeyboardInterrupt:
        console.print("Bridge to'xtatilmoqda...")
    finally:
        bridge.stop()

license_app = typer.Typer(
    name="license",
    help="Ed25519 imzolangan lokal litsenziya holati va aktivatsiya.",
    no_args_is_help=True,
)
app.add_typer(license_app, name="license")


@license_app.command("status")
def license_status(
    license_dir: Annotated[
        Path | None,
        typer.Option("--license-dir", help="Lokal litsenziya papkasi."),
    ] = None,
    token: Annotated[
        Path | None,
        typer.Option("--token", help="Ixtiyoriy imzolangan token JSON fayli."),
    ] = None,
    public_keys: Annotated[
        Path | None,
        typer.Option("--public-keys", help="Ed25519 ochiq kalitlar JSON fayli."),
    ] = None,
    device_id: Annotated[
        str | None,
        typer.Option("--device-id", help="Qurilma identifikatori."),
    ] = None,
) -> None:
    """Lokal imzolangan litsenziya holatini tekshiradi."""
    decision = evaluate_local_license(
        license_dir=license_dir,
        token_path=token,
        public_keys_path=public_keys,
        device_id=device_id,
    )
    resolved_device = device_id or get_or_create_device_id(license_dir)
    console.print(f"Qurilma ID: [bold]{resolved_device}[/bold]")
    console.print(f"Holat: [bold]{decision.state}[/bold] ({decision.reason})")
    console.print(f"Reja: {decision.plan or 'yoq'} | Max slotlar: {decision.max_slots}")
    features_text = ", ".join(decision.features) if decision.features else "asosiy"
    console.print(f"Tanlangan funksiyalar: {features_text}")
    console.print(
        f"AI kreditlari: {decision.ai_credits_remaining} "
        f"(carry-over: {decision.ai_credits_carryover})"
    )
    console.print(f"Loyihalarni ochish: {decision.can_open_projects}")
    console.print(f"Yangi ish boshlash: {decision.can_start_jobs}")
    console.print(f"Eksport ruxsati: {decision.can_export}")


@license_app.command("activate")
def license_activate(
    token: Annotated[
        Path,
        typer.Option("--token", exists=True, dir_okay=False, readable=True),
    ],
    public_keys: Annotated[
        Path,
        typer.Option("--public-keys", exists=True, dir_okay=False, readable=True),
    ],
    license_dir: Annotated[
        Path | None,
        typer.Option("--license-dir", help="Saqlash papkasi."),
    ] = None,
    device_id: Annotated[
        str | None,
        typer.Option("--device-id", help="Qurilma identifikatori."),
    ] = None,
) -> None:
    """Imzolangan litsenziya tokenini tekshiradi va lokal saqlaydi."""
    try:
        decision = install_local_license(
            token,
            public_keys_path=public_keys,
            license_dir=license_dir,
            device_id=device_id,
        )
    except Exception as exc:
        err_console.print(f"[red]Litsenziya xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if decision.state != "active":
        err_console.print(
            f"[red]Litsenziya faollashtirilmadi:[/red] {decision.state} ({decision.reason})"
        )
        raise typer.Exit(code=1)
    console.print(
        f"[green]Litsenziya faol:[/green] reja={decision.plan}, muddat={decision.expires_at}"
    )


@license_app.command("login")
def license_login(
    email: Annotated[str, typer.Option("--email", help="Studio AI hisob email manzili.")],
    key: Annotated[str, typer.Option("--key", help="Aktivatsiya kaliti (KP-...).")],
    cloud_url: Annotated[
        str | None,
        typer.Option("--cloud-url", help=f"Studio AI bulut server manzili (standart: {DEFAULT_CLOUD_URL})."),
    ] = None,
    device_name: Annotated[
        str | None,
        typer.Option("--device-name", help="Kabinetda ko'rinadigan kompyuter nomi."),
    ] = None,
    license_dir: Annotated[
        Path | None,
        typer.Option("--license-dir", help="Lokal litsenziya papkasi."),
    ] = None,
) -> None:
    """Bulut server orqali qurilmani email va aktivatsiya kaliti bilan faollashtiradi."""
    try:
        decision = activate_cloud_license(
            email,
            key,
            cloud_url=cloud_url,
            license_dir=license_dir,
            device_name=device_name,
        )
    except Exception as exc:
        err_console.print(f"[red]Bulut faollashtirish xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if decision.state != "active":
        err_console.print(
            f"[red]Litsenziya faollashtirilmadi:[/red] {decision.state} ({decision.reason})"
        )
        raise typer.Exit(code=1)
    console.print(
        f"[green]Qurilma faollashtirildi:[/green] hisob={decision.account_email}, "
        f"reja={decision.plan}, muddat={decision.expires_at}"
    )


@license_app.command("logout")
def license_logout(
    license_dir: Annotated[
        Path | None,
        typer.Option("--license-dir", help="Lokal litsenziya papkasi."),
    ] = None,
) -> None:
    """Mahalliy saqlangan bulut litsenziya sessiyasini o'chiradi."""
    clear_cloud_license(license_dir=license_dir)
    console.print("[green]Bulut litsenziya sessiyasi tozalandi.[/green]")


update_app = typer.Typer(
    name="update",
    help="Ed25519 imzolangan yangilanish manifestlarini tekshirish va yuklash.",
    no_args_is_help=True,
)
app.add_typer(update_app, name="update")


@update_app.command("check")
def update_check(
    manifest: Annotated[
        str,
        typer.Option("--manifest", help="Imzolangan manifest HTTPS URL yoki lokal fayl yo'li."),
    ],
    public_keys: Annotated[
        Path,
        typer.Option("--public-keys", exists=True, dir_okay=False, readable=True),
    ],
    config: _ConfigOption = None,
    staging_root: Annotated[
        Path | None,
        typer.Option("--staging-root", help="Yuklash uchun xavfsiz staging papkasi."),
    ] = None,
) -> None:
    """Imzolangan manifestni tekshiradi va mavjud yangilanishlarni ko'rsatadi."""
    cfg = load_config(config) if config is not None else None
    try:
        manager = build_update_manager(public_keys, config=cfg, staging_root=staging_root)
        signed_manifest = read_signed_manifest(manifest, manager)
        plan = manager.check_for_updates(signed_manifest, current_version=__version__)
    except (UpdateError, ValueError) as exc:
        err_console.print(f"[red]Yangilanish tekshiruvi xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Joriy versiya: {plan.current_version}")
    console.print(f"Manifest versiyasi: {plan.target_version} ({plan.channel})")
    console.print(f"Ilova yangilanishi bor: {plan.app_update_available}")
    console.print(f"Komponent yangilanishlari: {len(plan.component_updates)} ta")


@update_app.command("stage")
def update_stage(
    manifest: Annotated[
        str,
        typer.Option("--manifest", help="Imzolangan manifest HTTPS URL yoki lokal fayl yo'li."),
    ],
    public_keys: Annotated[
        Path,
        typer.Option("--public-keys", exists=True, dir_okay=False, readable=True),
    ],
    component_id: Annotated[
        str | None,
        typer.Option("--component", help="Faqat bitta komponent ID ni yuklash."),
    ] = None,
    config: _ConfigOption = None,
    staging_root: Annotated[
        Path | None,
        typer.Option("--staging-root", help="Yuklash uchun xavfsiz staging papkasi."),
    ] = None,
) -> None:
    """Yangilanish paketlarini SHA-256 tekshiruvi bilan staging papkaga yuklaydi."""
    cfg = load_config(config) if config is not None else None
    try:
        manager = build_update_manager(public_keys, config=cfg, staging_root=staging_root)
        signed_manifest = read_signed_manifest(manifest, manager)
        plan = manager.check_for_updates(signed_manifest, current_version=__version__)
        targets = [
            item
            for item in plan.component_updates
            if component_id is None or item.component_id == component_id
        ]
        if component_id is not None and not targets:
            raise UpdateError(f"Komponent topilmadi yoki yangilanish shart emas: {component_id}")
        staged = [manager.stage_component(item) for item in targets]
    except (UpdateError, ValueError) as exc:
        err_console.print(f"[red]Yangilanish yuklash xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Staging yakunlandi:[/green] {len(staged)} ta paket tayyor.")
    for item_path in staged:
        console.print(f" - {item_path}", soft_wrap=True)


@update_app.command("install")
def update_install(
    staged_file: Annotated[
        Path,
        typer.Option("--staged", exists=True, dir_okay=False, readable=True),
    ],
    target_file: Annotated[
        Path,
        typer.Option("--target", dir_okay=False, help="O'rnatiladigan maqsad fayl."),
    ],
    expected_sha256: Annotated[
        str,
        typer.Option("--sha256", help="Kutilgan SHA-256 checksum."),
    ],
    public_keys: Annotated[
        Path,
        typer.Option("--public-keys", exists=True, dir_okay=False, readable=True),
    ],
    config: _ConfigOption = None,
    staging_root: Annotated[
        Path | None,
        typer.Option("--staging-root", help="Staging papkasi."),
    ] = None,
) -> None:
    """Staging paketni tekshirib atomik o'rnatadi va rollback zaxirasini yaratadi."""
    cfg = load_config(config) if config is not None else None
    try:
        manager = build_update_manager(public_keys, config=cfg, staging_root=staging_root)
        installed = manager.install_staged_component(
            staged_file,
            target_file=target_file,
            expected_sha256=expected_sha256,
        )
    except (UpdateError, ValueError, OSError) as exc:
        err_console.print(f"[red]O'rnatish xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Yangilanish o'rnatildi:[/green] {installed}", soft_wrap=True)


@update_app.command("rollback")
def update_rollback(
    public_keys: Annotated[
        Path,
        typer.Option("--public-keys", exists=True, dir_okay=False, readable=True),
    ],
    config: _ConfigOption = None,
    staging_root: Annotated[
        Path | None,
        typer.Option("--staging-root", help="Staging papkasi."),
    ] = None,
) -> None:
    """Oxirgi o'rnatilgan yangilanishni rollback zaxirasidan tiklaydi."""
    cfg = load_config(config) if config is not None else None
    try:
        manager = build_update_manager(public_keys, config=cfg, staging_root=staging_root)
        restored = manager.rollback_last_install()
    except (UpdateError, ValueError, OSError) as exc:
        err_console.print(f"[red]Rollback xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Oldingi holat tiklandi:[/green] {restored}", soft_wrap=True)


memory_app = typer.Typer(
    name="memory",
    help="Hybrid Creative Memory holati va montaj tasdiq/rad fikrlarini saqlash.",
    no_args_is_help=True,
)
app.add_typer(memory_app, name="memory")


@memory_app.command("status")
def memory_status(
    memory_file: Annotated[
        Path | None,
        typer.Option("--memory-file", help="Ixtiyoriy creative_memory.json yo'li."),
    ] = None,
) -> None:
    """Foydalanuvchining o'rganilgan profil xotirasini ko'rsatadi."""
    memory = load_creative_memory(memory_file)
    console.print(f"Profillar soni: {len(memory.profile_memories)}")
    console.print(f"Fikr yozuvlari: {len(memory.feedback_history)}")
    for pid, prof in sorted(memory.profile_memories.items()):
        console.print(
            f" - {pid}: +{prof.accepted_count} / -{prof.rejected_count} | "
            f"pacing_bias={prof.pacing_bias_seconds:+.2f}s"
        )


@memory_app.command("feedback")
def memory_feedback(
    profile: Annotated[str, typer.Option("--profile", help="Profil ID.")],
    suggestion: Annotated[
        str,
        typer.Option("--suggestion", help="Taklif turi (masalan pacing, transition)."),
    ],
    accepted: Annotated[
        bool,
        typer.Option("--accepted/--rejected", help="Taklif tasdiqlandimi yoki rad etildimi."),
    ] = True,
    pacing_delta: Annotated[
        float,
        typer.Option("--pacing-delta", help="Temp o'zgarishi (soniya, -10..10)."),
    ] = 0.0,
    note: Annotated[str, typer.Option("--note", help="Izoh.")] = "",
    memory_file: Annotated[
        Path | None,
        typer.Option("--memory-file", help="Ixtiyoriy creative_memory.json yo'li."),
    ] = None,
) -> None:
    """Creative Memory ga foydalanuvchi qarorini yozadi."""
    memory = load_creative_memory(memory_file)
    prof = memory.record_feedback(
        profile_id=profile,
        suggestion_kind=suggestion,
        accepted=accepted,
        pacing_delta_seconds=pacing_delta,
        note=note,
    )
    saved = save_creative_memory(memory, memory_file)
    console.print(
        f"[green]Xotira yangilandi:[/green] {profile} "
        f"(+{prof.accepted_count}/-{prof.rejected_count}) -> {saved}"
    )


timeline_app = typer.Typer(
    name="timeline",
    help="Timeline V3 loyihasini validatsiya qilish va FCP7 XML eksporti.",
    no_args_is_help=True,
)
app.add_typer(timeline_app, name="timeline")


@timeline_app.command("export-v3")
def timeline_export_v3(
    project_file: Annotated[
        Path,
        typer.Option("--project", "-p", exists=True, dir_okay=False, readable=True),
    ],
    source_root: Annotated[
        Path | None,
        typer.Option("--source-root", help="Tasdiqlangan SOURCE ildiz papkasi."),
    ] = None,
    include_xml: Annotated[
        bool,
        typer.Option("--xml/--no-xml", help="FCP7 XML eksportini ham yaratish."),
    ] = True,
    config: _ConfigOption = None,
) -> None:
    """TimelineProject JSON dan EDL V3 va ixtiyoriy FCP7 XML eksport qiladi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    resolved_source = source_root or (policy.sources[0] if policy.sources else None)
    if resolved_source is None:
        err_console.print("[red]SOURCE ildizi ko'rsatilmagan.[/red]")
        raise typer.Exit(code=2)
    try:
        payload = json.loads(project_file.read_text(encoding="utf-8"))
        project = TimelineProject.model_validate(payload)
        report = export_project_timeline(
            project,
            source_root=resolved_source,
            policy=policy,
            include_fcp7_xml=include_xml,
        )
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        err_console.print(f"[red]Timeline V3 xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    except WeddingEditorError as exc:
        err_console.print(f"[red]Timeline V3 xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Timeline V3 eksporti tayyor.[/green]")
    console.print(f"EDL V3 JSON: [bold]{report['edl_v3_json']}[/bold]", soft_wrap=True)
    if report.get("fcp7_xml"):
        console.print(f"Timeline V3 XML: [bold]{report['fcp7_xml']}[/bold]", soft_wrap=True)


job_app = typer.Typer(
    name="job",
    help="Orchestration nazorati ostida AI Core montaj ishini bajarish.",
    no_args_is_help=True,
)
app.add_typer(job_app, name="job")


@job_app.command("run")
def job_run(
    index: Annotated[
        Path,
        typer.Option("--index", "-i", exists=True, dir_okay=False, readable=True),
    ],
    profile: Annotated[
        str,
        typer.Option("--profile", help="Ijodiy profil identifikatori."),
    ] = "wedding_cinematic",
    sequence_name: Annotated[
        str,
        typer.Option("--sequence-name", help="Premiere sequence nomi."),
    ] = "AI Editor Auto Edit",
    limit: Annotated[
        int | None,
        typer.Option("--limit", min=1, help="Ixtiyoriy video cheklovi."),
    ] = None,
    preset: Annotated[
        str,
        typer.Option("--preset", help="Render preset ID (masalan h264_delivery)."),
    ] = "h264_delivery",
    lang: Annotated[
        str,
        typer.Option("--lang", help="Subtitr tili: uz, ru yoki en."),
    ] = "uz",
    transcript: Annotated[
        Path | None,
        typer.Option("--transcript", exists=True, dir_okay=False, readable=True),
    ] = None,
    snapshot: Annotated[
        Path | None,
        typer.Option(
            "--snapshot",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Edit Preservation uchun Premiere SequenceSnapshot JSON.",
        ),
    ] = None,
    use_memory: Annotated[
        bool,
        typer.Option("--use-memory/--no-memory", help="Hybrid Creative Memory ni qo'llash."),
    ] = True,
    enforce_license: Annotated[
        bool,
        typer.Option(
            "--enforce-license",
            help="Lokal imzolangan yoki bulut litsenziyasini majburiy tekshirish.",
        ),
    ] = False,
    config: _ConfigOption = None,
) -> None:
    """Orchestration state-machine va checkpoint bilan avtomatik montajni bajaradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    if enforce_license or os.environ.get("STUDIO_AI_ENFORCE_LICENSE") == "1":
        decision = evaluate_local_license()
        if not decision.can_start_jobs:
            err_console.print(
                f"[red]Litsenziya ruxsati yo'q:[/red] {decision.state} ({decision.reason})"
            )
            raise typer.Exit(code=1)
    resolved_lang: SupportedLanguage = (
        lang if lang in {"uz", "ru", "en"} else "uz"  # type: ignore[assignment]
    )
    creative_memory = load_creative_memory() if use_memory else None
    seq_snapshot: SequenceSnapshot | None = None
    if snapshot is not None:
        try:
            seq_snapshot = SequenceSnapshot.model_validate_json(
                snapshot.read_text(encoding="utf-8")
            )
        except (OSError, ValidationError, ValueError) as exc:
            err_console.print(f"[red]Snapshot xatosi:[/red] {exc}")
            raise typer.Exit(code=1) from exc
    try:
        report, checkpoint = run_orchestrated_auto(
            index,
            config=cfg,
            policy=policy,
            profile_id=profile,
            sequence_name=sequence_name,
            limit=limit,
            render_preset_id=preset,
            subtitle_language=resolved_lang,
            transcript_path=transcript,
            creative_memory=creative_memory,
            user_sequence_snapshot=seq_snapshot,
        )
    except (WeddingEditorError, ValueError) as exc:
        err_console.print(f"[red]Orchestrated job xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Orchestrated montaj yakunlandi.[/green]")
    console.print(f"Job ID: {checkpoint.job_id} | Holat: {checkpoint.job_state.value}")
    console.print(f"Bosqichlar: {', '.join(checkpoint.completed_stage_ids)}")
    console.print(f"Premiere XML: [bold]{report['premiere_xml']}[/bold]", soft_wrap=True)


@job_app.command("resume")
def job_resume(
    checkpoint: Annotated[
        Path,
        typer.Option("--checkpoint", "-c", exists=True, dir_okay=False, readable=True),
    ],
    index: Annotated[
        Path,
        typer.Option("--index", "-i", exists=True, dir_okay=False, readable=True),
    ],
    sequence_name: Annotated[
        str,
        typer.Option("--sequence-name", help="Premiere sequence nomi."),
    ] = "AI Editor Auto Edit",
    limit: Annotated[
        int | None,
        typer.Option("--limit", min=1, help="Ixtiyoriy video cheklovi."),
    ] = None,
    preset: Annotated[
        str,
        typer.Option("--preset", help="Render preset ID (masalan h264_delivery)."),
    ] = "h264_delivery",
    lang: Annotated[
        str,
        typer.Option("--lang", help="Subtitr tili: uz, ru yoki en."),
    ] = "uz",
    transcript: Annotated[
        Path | None,
        typer.Option("--transcript", exists=True, dir_okay=False, readable=True),
    ] = None,
    config: _ConfigOption = None,
) -> None:
    """Uzilgan orchestrated ishni oxirgi xavfsiz checkpointdan davom ettiradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    resolved_lang: SupportedLanguage = (
        lang if lang in {"uz", "ru", "en"} else "uz"  # type: ignore[assignment]
    )
    try:
        report, restored = resume_auto_job(
            checkpoint,
            index,
            config=cfg,
            policy=policy,
            sequence_name=sequence_name,
            limit=limit,
            render_preset_id=preset,
            subtitle_language=resolved_lang,
            transcript_path=transcript,
        )
    except (WeddingEditorError, ValueError) as exc:
        err_console.print(f"[red]Checkpoint tiklash xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Ish checkpointdan yakunlandi.[/green]")
    console.print(f"Job ID: {restored.job_id} | Holat: {restored.job_state.value}")
    if report and report.get("premiere_xml"):
        console.print(f"Premiere XML: [bold]{report['premiere_xml']}[/bold]", soft_wrap=True)


render_app = typer.Typer(
    name="render",
    help="Tasdiqlangan RenderJob faylini lokal FFmpeg orqali xavfsiz render qilish.",
    no_args_is_help=True,
)
app.add_typer(render_app, name="render")


@render_app.command("run")
def render_run(
    job_file: Annotated[
        Path,
        typer.Option("--job", "-j", exists=True, dir_okay=False, readable=True),
    ],
    config: _ConfigOption = None,
) -> None:
    """Tasdiqlangan render_job.json asosida yakuniy videoni render qiladi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    try:
        job = RenderJob.model_validate_json(job_file.read_text(encoding="utf-8"))
        result = execute_render_job(job, config=cfg, policy=policy)
    except (OSError, ValidationError, ValueError, WeddingEditorError) as exc:
        err_console.print(f"[red]Render xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Render muvaffaqiyatli yakunlandi.[/green]")
    console.print(f"Fayl: [bold]{result.output_path}[/bold]", soft_wrap=True)
    console.print(f"SHA-256: {result.output_sha256}")
    console.print(f"Kvitsiya (receipt): {result.receipt_path}", soft_wrap=True)


@render_app.command("enqueue")
def render_enqueue(
    job_file: Annotated[
        Path,
        typer.Option("--job", "-j", exists=True, dir_okay=False, readable=True),
    ],
    queue_dir: Annotated[
        Path | None,
        typer.Option("--queue-dir", help="Navbat holati saqlanadigan OUTPUT papka."),
    ] = None,
    config: _ConfigOption = None,
) -> None:
    """RenderJob faylini lokal render navbatiga qo'shadi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    target_dir = queue_dir or (policy.output_root / "render_queue")
    try:
        job = RenderJob.model_validate_json(job_file.read_text(encoding="utf-8"))
        mgr = RenderManager(target_dir, config=cfg, policy=policy)
        entry = mgr.submit(job)
    except (OSError, PermissionError, ValidationError, ValueError, WeddingEditorError) as exc:
        err_console.print(f"[red]Navbat xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"[green]Navbatga qo'shildi:[/green] {entry.job_id} ({entry.state})")


@render_app.command("queue")
def render_queue_status(
    queue_dir: Annotated[
        Path | None,
        typer.Option("--queue-dir", help="Navbat holati saqlanadigan OUTPUT papka."),
    ] = None,
    run_next: Annotated[
        bool,
        typer.Option("--run-next", help="Navbatdagi birinchi ishni darhol ishga tushirish."),
    ] = False,
    config: _ConfigOption = None,
) -> None:
    """Lokal render navbati holatini ko'rsatadi yoki keyingi ishni bajaradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    target_dir = queue_dir or (policy.output_root / "render_queue")
    try:
        mgr = RenderManager(target_dir, config=cfg, policy=policy)
        if run_next:
            ran = mgr.run_next()
            if ran is None:
                console.print("Navbatda bajariladigan ish yo'q.")
            else:
                console.print(f"Bajarildi: {ran.job_id} -> {ran.state}")
        entries = mgr.list_entries()
    except (OSError, PermissionError, ValueError, WeddingEditorError) as exc:
        err_console.print(f"[red]Navbat holati xatosi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Jami navbat yozuvlari: {len(entries)}")
    for item in entries:
        console.print(f" - {item.job_id}: {item.state} ({item.progress_percent}%)")

@app.command("gui")
def gui(config: _ConfigOption = None) -> None:
    """Lokal grafik interfeysni ishga tushiradi (internet talab qilinmaydi)."""
    from .gui import launch_gui

    launch_gui(config)


def main() -> None:
    """Entry point."""
    _force_utf8_streams()
    try:
        app()
    except WeddingEditorError as exc:
        err_console.print(f"[red]Xato:[/red] {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
