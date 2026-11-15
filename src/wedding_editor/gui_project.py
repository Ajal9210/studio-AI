"""Loyiha servisi: himoyalangan output ichida loyiha metadata'sini boshqaradi.

Modul GUI oynasidan mustaqil — ``tkinter`` import qilmaydi va ``tk.Tk()``
yaratmaydi, shuning uchun headless test qilinadi.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .core.config import AppConfig
from .core.creative_profiles import load_profile_catalog
from .core.errors import ConfigError, WeddingEditorError
from .core.policy import ProtectionPolicy, build_policy
from .core.safe_io import SafeWriter

__all__ = [
    "LEGACY_PROJECT_SCHEMA",
    "PROJECT_SCHEMA",
    "_project_rows",
    "_slugify",
    "create_project",
]

PROJECT_SCHEMA = "ai-editor-project/1"
LEGACY_PROJECT_SCHEMA = "wedding-project/1"


def _slugify(title: str) -> str:
    slug = re.sub(r"[^\w-]+", "-", title.casefold(), flags=re.UNICODE).strip("-_")
    return re.sub(r"-{2,}", "-", slug)[:48].strip("-_") or "tuy"


def create_project(
    config: AppConfig,
    title: str,
    *,
    project_type: str = "wedding",
    profile_id: str | None = None,
    now: datetime | None = None,
) -> tuple[Path, dict[str, str]]:
    """Create universal project metadata inside the protected output root only."""
    clean_title = title.strip()
    if not clean_title or len(clean_title) > 80:
        raise ValueError("Loyiha nomi 1 dan 80 belgigacha bo'lishi kerak.")
    if config.output_root is None:
        raise ConfigError("Output ildizi sozlanmagan.")

    catalog = load_profile_catalog()
    profile = catalog.default_for(project_type) if profile_id is None else catalog.get(profile_id)
    if profile.project_type != project_type:
        raise ValueError(
            f"Tanlangan profil loyiha turiga mos emas: {profile.profile_id} "
            f"({profile.project_type} != {project_type})."
        )

    policy = build_policy(
        sources=config.source_roots,
        output_root=config.output_root,
        tools_dir=config.ffmpeg_dir if config.ffmpeg_dir.is_dir() else None,
    )
    stamp_time = now or datetime.now().astimezone()
    base = f"project-{stamp_time:%Y%m%d-%H%M%S}-{_slugify(clean_title)}"
    for suffix in range(1, 101):
        name = base if suffix == 1 else f"{base}-{suffix}"
        folder = policy.output_root / name
        policy.assert_writable(folder / "project.json")
        writer = SafeWriter(folder)
        try:
            writer.ensure_root(fresh=True)
        except FileExistsError:
            continue
        payload = {
            "schema": PROJECT_SCHEMA,
            "project_id": name,
            "title": clean_title,
            "created_at": stamp_time.isoformat(timespec="seconds"),
            "status": "new",
            "project_type": profile.project_type,
            "profile_id": profile.profile_id,
            "profile_name": profile.name,
        }
        writer.write_json("project.json", payload)
        return folder, payload
    raise FileExistsError("Yangi loyiha uchun bo'sh papka nomi topilmadi.")


def _project_rows(policy: ProtectionPolicy) -> list[tuple[Path, dict[str, str]]]:
    rows = []
    for metadata in policy.output_root.glob("project-*/project.json"):
        try:
            policy.assert_readable(metadata)
            payload = json.loads(metadata.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and payload.get("schema") in {
                PROJECT_SCHEMA,
                LEGACY_PROJECT_SCHEMA,
            }:
                rows.append((metadata.parent, payload))
        except (OSError, ValueError, TypeError, WeddingEditorError):
            continue
    return sorted(rows, key=lambda row: str(row[1].get("created_at", "")), reverse=True)
