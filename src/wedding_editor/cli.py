"""Buyruq qatori interfeysi (CLI).

Phase 0 da faqat: ``version``, ``doctor``, ``config``.
Keyingi bosqichlarda: ``analyze``, ``plan``, ``export``, ``run``.
"""

from __future__ import annotations

import contextlib
import json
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
from .automation import run_auto_pipeline
from .core.audit import AUDIT_RELATIVE, AuditLog, verify_chain
from .core.config import AppConfig, load_config
from .core.errors import AuditIntegrityError, ConfigError, WeddingEditorError
from .core.ingest import write_media_index
from .core.logging import setup_logging
from .core.manifest import ManifestSession, latest_run_dir, new_run_dir, verify_run
from .core.models import EDLSchema
from .core.policy import PathRole, ProtectionPolicy, build_policy
from .core.runtime_guard import install_runtime_audit_hook
from .core.safe_io import SafeWriter
from .doctor import Check, has_failures, run_doctor
from .diagnostics.center import write_diagnostic_center_report
from .premiere_bridge import PremiereBridge

license_app = typer.Typer(
    name="license",
    help="Studio AI litsenziyasini boshqarish.",
    no_args_is_help=True,
)


app = typer.Typer(
    name="studio-ai",
    help="Studio AI: universal video-production workflow and Premiere Pro integration.",
    add_completion=False,
    no_args_is_help=True,
)
console = Console()
app.add_typer(license_app, name="license")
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


@app.command("diagnostics")
def diagnostics_collect(
    output: Annotated[
        Path,
        typer.Option(
            "--output",
            "-o",
            help="Hisobot JSON fayli uchun yangi manzil (mavjud fayl bosilmaydi).",
        ),
    ],
) -> None:
    """Maxfiy ma'lumotlarsiz lokal diagnostika hisobotini yaratadi."""
    try:
        report = write_diagnostic_center_report(output)
    except (OSError, FileExistsError, ValueError) as exc:
        err_console.print(f"[red]Diagnostika hisoboti yaratilmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Diagnostika hisoboti yaratildi.[/green]")
    console.print(f"Qaror: [bold]{report['decision']}[/bold] | {report['decision_reason']}")
    summary = report["summary"]
    console.print(
        f"Tekshiruvlar: PASS={summary['pass']} WARN={summary['warn']} "
        f"FAIL={summary['fail']} NOT_RUN={summary['not_run']}"
    )
    for check in report["checks"]:
        console.print(f"{check['status']}: {check['name']} | {check['evidence']}")
    console.print("Hisobot faqat lokal saqlandi; Cloud'ga yuborilmadi.")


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
) -> None:
    """Bitta buyruqda media tahlili, EDL va Premiere XML tayyorlaydi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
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
    console.print(
        f"Hisobot: {Path(report['premiere_xml']).parent / 'auto_report.json'}",
        soft_wrap=True,
    )
    console.print("Asl media o'zgartirilmadi. Premiere loyihasi ochilmadi yoki tahrirlanmadi.")


@app.command("bridge")
def premiere_bridge(
    config: _ConfigOption = None,
    port: Annotated[int, typer.Option("--port", min=1024, max=65535)] = 8765,
    source_root: Annotated[
        Path | None,
        typer.Option("--source-root", help="Multicam handoff uchun SOURCE ildizi."),
    ] = None,
) -> None:
    """Premiere CEP panel uchun faqat localhost'da Bridge serverni ishga tushiradi."""
    cfg = _load_config_or_exit(config)
    policy = _build_policy_or_exit(cfg)
    if source_root is None:
        if len(policy.sources) != 1:
            raise typer.BadParameter("SOURCE root aniq ko'rsatilishi kerak: --source-root PATH")
        source_root = policy.sources[0]
    source_root = source_root.resolve()
    if policy.role_of(source_root) is not PathRole.SOURCE or not source_root.is_dir():
        raise typer.BadParameter(
            "--source-root config'dagi ruxsat etilgan SOURCE ichida bo'lishi kerak"
        )
    from .licensing.runtime import LicenseRuntimeError, create_license_runtime

    try:
        credential = create_license_runtime().require_active_bridge_credential()
    except LicenseRuntimeError as exc:
        err_console.print(
            f"[red]Litsenziya Bridge'ni ishga tushirishga ruxsat bermadi:[/red] {exc}"
        )
        raise typer.Exit(code=1) from exc
    bridge = PremiereBridge(policy.output_root, source_root=source_root, token=credential.token)
    try:
        host, actual_port = bridge.start(port=port)
    except OSError as exc:
        err_console.print(f"[red]Premiere Bridge ishga tushmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]AI Editor Premiere Bridge ishlayapti.[/green]")
    console.print(f"Manzil: http://{host}:{actual_port}")
    console.print(f"Token: [bold]{bridge.token}[/bold]")
    console.print("Premiere panelida tokenni kiriting.")
    console.print(
        "Studio AI oynasida handoff.json tanlang; preflight va ikki bosqichli tasdiq ishlaydi."
    )
    console.print("To'xtatish uchun Ctrl+C bosing.")
    try:
        while True:
            import time

            time.sleep(1)
    except KeyboardInterrupt:
        console.print("Bridge to'xtatilmoqda...")
    finally:
        bridge.stop()


@license_app.command("activate")
def license_activate(
    token_file: Annotated[
        Path,
        typer.Option("--token-file", exists=True, dir_okay=False, readable=True,
                     help="Server bergan imzolangan litsenziya tokeni fayli."),
    ],
) -> None:
    """Imzolangan litsenziyani joriy Windows qurilmasida faollashtiradi."""
    from .licensing.runtime import LicenseRuntimeError, create_license_runtime

    try:
        token = token_file.read_text(encoding="utf-8").strip()
        activation = create_license_runtime().activate(token)
    except (OSError, LicenseRuntimeError) as exc:
        err_console.print(f"[red]Litsenziya faollashtirilmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print("[green]Litsenziya faollashtirildi.[/green]")
    console.print(f"Reja: {activation.plan}")
    expires = datetime.fromtimestamp(activation.expires_at).isoformat()
    console.print(f"Amal qilish muddati: {expires}")
    console.print("Bridge pairing xavfsiz saqlandi. Token ekranga chiqarilmadi.")


@license_app.command("status")
def license_status() -> None:
    """Saqlangan litsenziyaning joriy lokal holatini ko'rsatadi."""
    from .licensing.runtime import LicenseRuntimeError, create_license_runtime

    try:
        decision = create_license_runtime().status()
    except LicenseRuntimeError as exc:
        err_console.print(f"[red]Litsenziya holatini o'qib bo'lmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(f"Holat: [bold]{decision.state}[/bold]")
    console.print(f"Sabab: {decision.reason}")
    if decision.plan:
        console.print(f"Reja: {decision.plan}")
    if decision.expires_at:
        expires = datetime.fromtimestamp(decision.expires_at).isoformat()
        console.print(f"Muddati: {expires}")



@license_app.command("device-id")
def license_device_id() -> None:
    """Litsenziya serveriga yuboriladigan joriy Windows qurilma ID sini ko'rsatadi."""
    from .licensing.runtime import LicenseRuntimeError, get_installation_device_id

    try:
        device_id = get_installation_device_id()
    except LicenseRuntimeError as exc:
        err_console.print(f"[red]Qurilma ID sini aniqlab bo'lmadi:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    console.print(device_id)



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
