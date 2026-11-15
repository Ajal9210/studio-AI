"""Safe loading of AI-generated RenderJob manifests for the desktop GUI."""

from __future__ import annotations

import json
from pathlib import Path

from wedding_editor.core.paths import normalize_path
from wedding_editor.core.policy import PathRole, ProtectionPolicy
from wedding_editor.render.plan import RenderJob

__all__ = ["load_render_job_manifest"]


def load_render_job_manifest(path: Path, policy: ProtectionPolicy) -> RenderJob:
    """Load a validated job from OUTPUT metadata without opening source media."""
    if path.is_symlink():
        raise ValueError("RenderJob manifest symlink bo?lishi mumkin emas.")
    manifest = path.resolve(strict=True)
    if not manifest.is_file():
        raise ValueError("RenderJob manifest oddiy, mavjud fayl bo?lishi kerak.")
    if not manifest.is_relative_to(policy.output_root):
        raise PermissionError("RenderJob manifest OUTPUT papkasi ichida emas.")
    if policy.role_of(manifest) is not PathRole.OUTPUT:
        raise PermissionError("RenderJob manifest uchun OUTPUT ruxsati yo?q.")
    if manifest.suffix.casefold() != ".json" or manifest.stat().st_size > 5 * 1024 * 1024:
        raise ValueError("RenderJob manifest JSON bo?lishi va 5 MB dan oshmasligi kerak.")
    policy.assert_readable(manifest)
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"RenderJob manifest o?qilmadi: {exc}") from exc
    job = RenderJob.model_validate(payload)

    raw_output = Path(job.output_path)
    if raw_output.is_symlink():
        raise ValueError("RenderJob output symlink bo?lishi mumkin emas.")
    output = normalize_path(raw_output)
    if not output.is_relative_to(policy.output_root):
        raise PermissionError("RenderJob output yo?li OUTPUT papkasidan tashqarida.")
    if policy.role_of(output) is not PathRole.OUTPUT:
        raise PermissionError("RenderJob output yo?li uchun OUTPUT ruxsati yo?q.")
    if output.exists() or output.is_symlink():
        raise FileExistsError("Natija fayli allaqachon mavjud. Ustidan yozish taqiqlangan.")
    receipt = policy.output_root / "render-receipts" / f"{job.job_id}.json"
    if receipt.exists() or receipt.is_symlink():
        raise FileExistsError("Ushbu RenderJob uchun receipt allaqachon mavjud.")

    for item in job.plan.inputs:
        source = normalize_path(item.source_path)
        if policy.role_of(source) is not PathRole.SOURCE or not source.is_file():
            raise PermissionError(f"Video manbasi tasdiqlangan SOURCE emas: {source}")
    for audio_asset in job.plan.audio_assets:
        source = normalize_path(audio_asset.source_path)
        if policy.role_of(source) is not PathRole.SOURCE or not source.is_file():
            raise PermissionError(f"Audio manbasi tasdiqlangan SOURCE emas: {source}")
    return job
