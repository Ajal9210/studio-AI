"""Read-only preflight for Studio AI Premiere hand-off packages.

This module validates OUTPUT artifacts and lexical media identity mappings only.
It never opens source media, starts Premiere, or queues an import command.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

_SCHEMA = "studio-ai-premiere-handoff/1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class PremiereHandoffPreflightError(ValueError):
    """Raised when a hand-off package fails its read-only safety checks."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative_path(value: Any, label: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or "\\" in value:
        raise PremiereHandoffPreflightError(f"{label} must be a POSIX relative path.")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise PremiereHandoffPreflightError(f"{label} contains an unsafe path.")
    return path


def _path_key(path: Path) -> str:
    return os.path.normcase(str(path.resolve(strict=False)))


def preflight_handoff_package(
    manifest_path: str | Path,
    *,
    output_root: str | Path,
    source_root: str | Path,
) -> dict[str, Any]:
    """Validate package integrity and XML-to-manifest source identities.

    The source root is used only to resolve path strings. No source file is
    stat'ed, opened, hashed, copied, moved, or modified.
    """
    try:
        output = Path(output_root).resolve(strict=True)
        source = Path(source_root).resolve(strict=True)
        manifest = Path(manifest_path).resolve(strict=True)
    except OSError as exc:
        raise PremiereHandoffPreflightError(
            f"Configured root or manifest is unavailable: {exc}"
        ) from exc

    if not output.is_dir() or not source.is_dir():
        raise PremiereHandoffPreflightError("OUTPUT and SOURCE roots must be existing directories.")
    if output == source or output.is_relative_to(source) or source.is_relative_to(output):
        raise PremiereHandoffPreflightError("SOURCE and OUTPUT roots must be separate.")
    if not manifest.is_file() or not manifest.is_relative_to(output):
        raise PremiereHandoffPreflightError("Manifest must be a file inside OUTPUT.")

    try:
        manifest_bytes = manifest.read_bytes()
        payload = json.loads(manifest_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PremiereHandoffPreflightError(f"Manifest cannot be read: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema") != _SCHEMA:
        raise PremiereHandoffPreflightError("Unsupported hand-off manifest schema.")
    if payload.get("status") != "ready_for_user_review":
        raise PremiereHandoffPreflightError("Package is not marked ready_for_user_review.")
    if payload.get("source_policy") != "read_only":
        raise PremiereHandoffPreflightError("Source policy must be read_only.")
    if (
        payload.get("automatic_import") is not False
        or payload.get("import_requires_user_confirmation") is not True
    ):
        raise PremiereHandoffPreflightError(
            "Import must remain disabled until explicit user confirmation."
        )

    sync_hash = payload.get("sync_map_sha256")
    xml_hash = payload.get("xml_sha256")
    if not isinstance(sync_hash, str) or not _SHA256.fullmatch(sync_hash):
        raise PremiereHandoffPreflightError("Sync Map digest must be a lowercase SHA-256 value.")
    if not isinstance(xml_hash, str) or not _SHA256.fullmatch(xml_hash):
        raise PremiereHandoffPreflightError("XML digest must be a lowercase SHA-256 value.")

    xml_relative = _relative_path(payload.get("xml_file"), "xml_file")
    package_root = manifest.parent.resolve(strict=True)
    try:
        xml_path = (package_root / Path(*xml_relative.parts)).resolve(strict=True)
    except OSError as exc:
        raise PremiereHandoffPreflightError(f"XML artifact is unavailable: {exc}") from exc
    if (
        not xml_path.is_file()
        or not xml_path.is_relative_to(package_root)
        or not xml_path.is_relative_to(output)
    ):
        raise PremiereHandoffPreflightError(
            "XML artifact must remain inside the package and OUTPUT."
        )
    actual_xml_hash = _sha256(xml_path)
    if actual_xml_hash != xml_hash:
        raise PremiereHandoffPreflightError("XML artifact SHA-256 does not match manifest.")

    media = payload.get("media")
    if not isinstance(media, list) or len(media) < 2:
        raise PremiereHandoffPreflightError("At least two camera media identities are required.")
    media_by_path: dict[str, str] = {}
    media_ids: set[str] = set()
    for item in media:
        if not isinstance(item, dict):
            raise PremiereHandoffPreflightError("Each media identity must be an object.")
        media_id = item.get("media_id")
        relative = _relative_path(item.get("relative_path"), "media.relative_path")
        size = item.get("size_bytes")
        digest = item.get("sha256")
        if not isinstance(media_id, str) or not media_id or media_id in media_ids:
            raise PremiereHandoffPreflightError("Media IDs must be unique non-empty strings.")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise PremiereHandoffPreflightError("Media size_bytes must be a non-negative integer.")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise PremiereHandoffPreflightError("Media SHA-256 must be lowercase hexadecimal.")
        source_path = (source / Path(*relative.parts)).resolve(strict=False)
        if not source_path.is_relative_to(source):
            raise PremiereHandoffPreflightError("Media path escapes SOURCE.")
        key = _path_key(source_path)
        if key in media_by_path:
            raise PremiereHandoffPreflightError("Manifest media paths resolve to duplicates.")
        media_by_path[key] = media_id
        media_ids.add(media_id)

    try:
        xml_root = ET.parse(xml_path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise PremiereHandoffPreflightError(f"Premiere XML cannot be parsed: {exc}") from exc
    if xml_root.tag != "xmeml" or xml_root.get("version") != "5":
        raise PremiereHandoffPreflightError("Expected an XMEML version 5 document.")
    sequence = xml_root.find("sequence")
    if sequence is None:
        raise PremiereHandoffPreflightError("Premiere XML has no sequence.")
    video_tracks = sequence.findall("./media/video/track")
    if len(video_tracks) < 2:
        raise PremiereHandoffPreflightError("Multicam XML must contain at least two video tracks.")

    xml_media_paths: set[str] = set()
    for file_node in sequence.findall(".//file"):
        raw_uri = file_node.findtext("pathurl")
        if not raw_uri:
            raise PremiereHandoffPreflightError("XML file reference is missing pathurl.")
        parsed = urlsplit(raw_uri)
        if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
            raise PremiereHandoffPreflightError("XML source references must be local file URIs.")
        decoded = url2pathname(unquote(parsed.path))
        if len(decoded) >= 4 and decoded[0] in ("/", "\\\\") and decoded[2:4] == ":\\\\":
            decoded = decoded[1:]
        key = _path_key(Path(decoded))
        if key not in media_by_path:
            raise PremiereHandoffPreflightError(
                "XML references a source path absent from manifest."
            )
        xml_media_paths.add(key)

    if xml_media_paths != set(media_by_path):
        raise PremiereHandoffPreflightError(
            "XML and manifest do not contain the same camera source set."
        )

    return {
        "status": "PASS",
        "schema": _SCHEMA,
        "media_count": len(media_by_path),
        "xml_media_count": len(xml_media_paths),
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "xml_sha256": actual_xml_hash,
        "xml_path": str(xml_path),
        "import_authorized": False,
        "user_confirmation_required": True,
        "bridge_command_queued": False,
        "source_media_opened": False,
    }


__all__ = ["PremiereHandoffPreflightError", "preflight_handoff_package"]
