"""Privacy-first local diagnostics for the Studio AI Test Agent.

This first iteration is read-only and offline. It reports coarse environment
facts only; it never collects usernames, hostnames, paths, filenames, media,
project contents, process command lines, environment variables, or secrets.
Cloud upload and background persistence are intentionally out of scope.
"""

from __future__ import annotations

import csv
import io
import json
import platform
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "studio-ai-diagnostic/1"
_ADOBE_APPS = {
    "premiere_pro": frozenset({"Adobe Premiere Pro.exe"}),
    "media_encoder": frozenset({"Adobe Media Encoder.exe"}),
}


def _installed_adobe_versions() -> dict[str, list[str]]:
    """Read Adobe uninstall display names/versions without returning install paths."""
    if sys.platform != "win32":
        return {key: [] for key in _ADOBE_APPS}
    try:
        import winreg
    except ImportError:
        return {key: [] for key in _ADOBE_APPS}

    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    found: dict[str, set[str]] = {key: set() for key in _ADOBE_APPS}
    for hive, root in roots:
        try:
            with winreg.OpenKey(hive, root) as parent:
                count = winreg.QueryInfoKey(parent)[0]
                for index in range(count):
                    try:
                        child_name = winreg.EnumKey(parent, index)
                        with winreg.OpenKey(parent, child_name) as child:
                            display_name = str(winreg.QueryValueEx(child, "DisplayName")[0])
                            try:
                                version = str(winreg.QueryValueEx(child, "DisplayVersion")[0])
                            except OSError:
                                version = "unknown"
                    except OSError:
                        continue
                    normalized = display_name.casefold()
                    if "premiere pro" in normalized:
                        found["premiere_pro"].add(version[:40])
                    elif "media encoder" in normalized:
                        found["media_encoder"].add(version[:40])
        except OSError:
            continue
    return {key: sorted(values) for key, values in found.items()}


def _running_adobe_processes() -> dict[str, bool]:
    """Return process-presence booleans only; discard all other tasklist fields."""
    result = {key: False for key in _ADOBE_APPS}
    if sys.platform != "win32":
        return result
    try:
        completed = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError):
        return result
    if completed.returncode != 0:
        return result
    names = set()
    for row in csv.reader(io.StringIO(completed.stdout)):
        if row and row[0]:
            names.add(row[0].strip().casefold())
    for key, expected in _ADOBE_APPS.items():
        result[key] = any(name.casefold() in names for name in expected)
    return result


def collect_diagnostic_report() -> dict[str, Any]:
    """Collect a bounded, privacy-safe, read-only diagnostic snapshot."""
    installed = _installed_adobe_versions()
    running = _running_adobe_processes()
    return {
        "schema": SCHEMA_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "collection_mode": "local_read_only",
        "privacy": {
            "media_collected": False,
            "project_content_collected": False,
            "local_paths_collected": False,
            "filenames_collected": False,
            "credentials_collected": False,
            "process_command_lines_collected": False,
            "cloud_upload_performed": False,
        },
        "system": {
            "os": platform.system(),
            "os_release": platform.release(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
        },
        "adobe": {
            "installed_versions": installed,
            "running": running,
        },
        "tools": {
            "ffmpeg_available": shutil.which("ffmpeg") is not None,
            "ffprobe_available": shutil.which("ffprobe") is not None,
        },
    }


def write_diagnostic_report(output_path: Path) -> dict[str, Any]:
    """Write a JSON report to an explicitly selected path; never overwrite."""
    target = output_path.expanduser()
    if target.exists():
        raise FileExistsError("Diagnostic report already exists; choose a new filename.")
    target.parent.mkdir(parents=True, exist_ok=True)
    report = collect_diagnostic_report()
    payload = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
    return report
