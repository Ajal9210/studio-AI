"""Resolve media-index entries to approved local source files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from wedding_editor.core.errors import MediaError
from wedding_editor.core.policy import PathRole, ProtectionPolicy


def resolve_index_record_path(
    record: dict[str, Any],
    *,
    source_root: Path,
    policy: ProtectionPolicy,
) -> Path:
    """Resolve legacy relative records or multi-root Premiere absolute records safely."""
    raw_absolute = record.get("source_path")
    if raw_absolute is not None:
        if not isinstance(raw_absolute, str) or not raw_absolute.strip():
            raise MediaError("Indexed source_path must be non-empty text.")
        candidate = Path(raw_absolute)
        if not candidate.is_absolute() or candidate.is_symlink():
            raise MediaError("Indexed source_path must be an absolute, non-symlink path.")
        try:
            resolved = candidate.resolve(strict=True)
        except OSError as exc:
            raise MediaError("Indexed source media is offline.", hint=str(exc)) from exc
        if not resolved.is_file() or policy.role_of(resolved) is not PathRole.SOURCE:
            raise MediaError("Indexed source media is outside approved SOURCE roots.")
        expected_size = record.get("size_bytes")
        if isinstance(expected_size, bool) or not isinstance(expected_size, int):
            raise MediaError("Indexed source media size is invalid.")
        if resolved.stat().st_size != expected_size:
            raise MediaError("Indexed source media changed size after indexing.")
        return resolved

    relative_value = record.get("relative_path")
    if not isinstance(relative_value, str) or not relative_value:
        raise MediaError("Indexed relative_path is missing.")
    relative = Path(relative_value)
    if relative.is_absolute() or any(part in {"..", ""} for part in relative.parts):
        raise MediaError("Indexed relative_path escapes its source root.")
    try:
        root = source_root.resolve(strict=True)
        resolved = (root / relative).resolve(strict=True)
    except OSError as exc:
        raise MediaError("Indexed source media is unavailable.", hint=str(exc)) from exc
    if not resolved.is_file() or not resolved.is_relative_to(root):
        raise MediaError("Indexed source media escapes its source root.")
    if policy.role_of(resolved) is not PathRole.SOURCE:
        raise MediaError("Indexed source media is outside approved SOURCE roots.")
    expected_size = record.get("size_bytes")
    if isinstance(expected_size, bool) or not isinstance(expected_size, int):
        raise MediaError("Indexed source media size is invalid.")
    if resolved.stat().st_size != expected_size:
        raise MediaError("Indexed source media changed size after indexing.")
    return resolved
