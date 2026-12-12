"""Read-only validator for Studio AI's user-confirmed Premiere hand-off package."""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

SCHEMA = "studio-ai-premiere-handoff/1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _safe_relative(raw: Any, label: str) -> PurePosixPath:
    if not isinstance(raw, str) or not raw or "\\" in raw:
        raise ValueError(f"{label} must be a non-empty POSIX relative path")
    value = PurePosixPath(raw)
    if value.is_absolute() or any(part in ("", ".", "..") for part in value.parts):
        raise ValueError(f"{label} contains an unsafe path")
    return value


def _normal_path(path: Path) -> str:
    return str(path.resolve(strict=False)).casefold()


def _validate_xml_media_mapping(xml_path: Path, media: list[dict[str, Any]],
                                source_root: Path) -> int:
    root = source_root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Source root must be an existing directory")
    expected: dict[str, str] = {}
    for item in media:
        relative = _safe_relative(item.get("relative_path"), "media relative_path")
        candidate = (root / Path(*relative.parts)).resolve(strict=False)
        if not candidate.is_relative_to(root):
            raise ValueError("Media path escapes the configured source root")
        key = _normal_path(candidate)
        if key in expected:
            raise ValueError("Manifest media paths resolve to duplicate source files")
        expected[key] = str(relative)

    actual: dict[str, str] = {}
    try:
        document = ET.parse(xml_path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"XML parse failed during media identity check: {exc}") from exc
    for file_node in document.findall(".//file"):
        raw_uri = file_node.findtext("pathurl")
        if not raw_uri:
            continue
        parsed = urlsplit(raw_uri)
        if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
            raise ValueError("XML media references must be local file URIs")
        decoded = url2pathname(unquote(parsed.path))
        # url2pathname may retain a leading slash before a Windows drive.
        if len(decoded) >= 4 and decoded[0] in ("/", "\\") and decoded[2:4] == ":\\":
            decoded = decoded[1:]
        candidate = Path(decoded).resolve(strict=False)
        key = _normal_path(candidate)
        if key in actual:
            continue
        actual[key] = raw_uri
    if set(actual) != set(expected):
        missing = len(set(expected) - set(actual))
        unexpected = len(set(actual) - set(expected))
        raise ValueError(
            f"XML/manifest media identity mismatch (missing XML refs: {missing}, "
            f"unlisted XML refs: {unexpected})"
        )
    return len(actual)


def validate_manifest(manifest_path: Path, output_root: Path,
                      source_root: Path | None = None) -> dict[str, int | str]:
    manifest = manifest_path.resolve(strict=True)
    root = output_root.resolve(strict=True)
    if not root.is_dir() or not manifest.is_relative_to(root) or not manifest.is_file():
        raise ValueError("Manifest must be a file inside the configured OUTPUT root")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema") != SCHEMA:
        raise ValueError("Unsupported hand-off manifest schema")
    if payload.get("status") != "ready_for_user_review":
        raise ValueError("Hand-off package is not ready for review")
    if payload.get("source_policy") != "read_only":
        raise ValueError("Source policy must remain read_only")
    if payload.get("automatic_import") is not False or payload.get("import_requires_user_confirmation") is not True:
        raise ValueError("Premiere import must require explicit user confirmation")

    xml_rel = _safe_relative(payload.get("xml_file"), "xml_file")
    xml_hash = payload.get("xml_sha256")
    sync_hash = payload.get("sync_map_sha256")
    if not isinstance(xml_hash, str) or not _SHA256.fullmatch(xml_hash):
        raise ValueError("xml_sha256 must be a lowercase SHA-256 digest")
    if not isinstance(sync_hash, str) or not _SHA256.fullmatch(sync_hash):
        raise ValueError("sync_map_sha256 must be a lowercase SHA-256 digest")
    package_root = manifest.parent.resolve(strict=True)
    xml_path = (package_root / Path(*xml_rel.parts)).resolve(strict=True)
    if not xml_path.is_relative_to(package_root) or not xml_path.is_relative_to(root) or not xml_path.is_file():
        raise ValueError("XML artifact must remain inside its package and OUTPUT root")
    if _digest(xml_path) != xml_hash:
        raise ValueError("XML artifact SHA-256 does not match hand-off manifest")

    media = payload.get("media")
    if not isinstance(media, list) or len(media) < 2:
        raise ValueError("Hand-off manifest requires at least two media identities")
    ids: set[str] = set()
    paths: set[str] = set()
    for item in media:
        if not isinstance(item, dict):
            raise ValueError("Media entries must be objects")
        media_id = item.get("media_id")
        relative = _safe_relative(item.get("relative_path"), "media relative_path")
        size = item.get("size_bytes")
        digest = item.get("sha256")
        if not isinstance(media_id, str) or not media_id or media_id in ids:
            raise ValueError("Media IDs must be unique non-empty strings")
        if str(relative) in paths:
            raise ValueError("Media relative paths must be unique")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError("Media size_bytes must be a non-negative integer")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            raise ValueError("Media SHA-256 must be a lowercase digest")
        ids.add(media_id)
        paths.add(str(relative))

    mapped_count = _validate_xml_media_mapping(xml_path, media, source_root) if source_root else -1
    return {"status": "PASS", "media_count": len(media), "xml_bytes": xml_path.stat().st_size,
            "xml_file": str(xml_rel), "xml_media_mapped": mapped_count}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--source-root", type=Path,
                        help="Optionally verify every XML file URI maps to a manifest media path.")
    args = parser.parse_args()
    try:
        result = validate_manifest(args.manifest, args.output_root, args.source_root)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Hand-off manifest: FAIL: {exc}")
        return 1
    print("Hand-off manifest: PASS")
    for key, value in result.items():
        print(f"{key}: {value}")
    print("No source media was opened; only the XML artifact and manifest were read.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
