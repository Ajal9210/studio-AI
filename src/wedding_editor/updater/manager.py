"""HTTPS-only updater that verifies hashes and stages files without executing them."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

from .models import UpdateComponent, UpdatePlan
from .verifier import UpdateManifestVerifier

_VERSION_PATTERN = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
MAX_MANIFEST_BYTES = 128 * 1024


class UpdateError(ValueError):
    """Raised when an update cannot be safely checked or staged."""


def _version_tuple(value: str) -> tuple[int, int, int]:
    match = _VERSION_PATTERN.fullmatch(value)
    if match is None:
        raise UpdateError(f"Invalid semantic version: {value}")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def default_staging_root() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KarimovProduction" / "AIEditor" / "updates"
    return Path.home() / "AppData" / "Local" / "KarimovProduction" / "AIEditor" / "updates"


class UpdateManager:
    """Checks signed manifests and stages hash-verified packages only.

    This class intentionally has no install, execute, extract or replace method.
    The final installer/apply workflow is deferred until the desktop package is
    approved and built.
    """

    def __init__(
        self,
        verifier: UpdateManifestVerifier,
        staging_root: Path | None = None,
        *,
        protected_roots: Sequence[Path] = (),
        opener: Callable[..., Any] | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.verifier = verifier
        self.staging_root = (staging_root or default_staging_root()).resolve()
        self.timeout = timeout
        self._opener = opener or urlopen
        for protected in protected_roots:
            protected_root = protected.resolve()
            if (
                self.staging_root == protected_root
                or self.staging_root.is_relative_to(protected_root)
                or protected_root.is_relative_to(self.staging_root)
            ):
                raise UpdateError(
                    "Update staging must be separate from protected source and output roots."
                )
        self.staging_root.mkdir(parents=True, exist_ok=True)

    def fetch_manifest(self, url: str) -> str:
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise UpdateError("Update manifest URL must use HTTPS.")
        try:
            with self._opener(url, timeout=self.timeout) as response:
                raw_value = response.read(MAX_MANIFEST_BYTES + 1)
                if not isinstance(raw_value, bytes):
                    raise UpdateError("Update manifest response must be binary data.")
                raw = raw_value
        except OSError as exc:
            raise UpdateError("Could not fetch the update manifest.") from exc
        if len(raw) > MAX_MANIFEST_BYTES:
            raise UpdateError("Update manifest exceeds the 128 KB safety limit.")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UpdateError("Update manifest must be UTF-8.") from exc

    def check_for_updates(
        self,
        signed_manifest: str,
        *,
        current_version: str,
        installed_components: Mapping[str, str] | None = None,
    ) -> UpdatePlan:
        current = _version_tuple(current_version)
        manifest = self.verifier.verify(signed_manifest)
        minimum = _version_tuple(manifest.minimum_app_version)
        target = _version_tuple(manifest.version)
        if current < minimum:
            raise UpdateError(
                "Current application version is below the manifest minimum supported version."
            )
        installed = installed_components or {}
        selected: list[UpdateComponent] = []
        for component in manifest.components:
            current_component = (
                current_version
                if component.kind == "application"
                else installed.get(component.component_id, "0.0.0")
            )
            if _version_tuple(component.version) > _version_tuple(current_component):
                selected.append(component)
        app_update = target > current
        return UpdatePlan(
            current_version=current_version,
            target_version=manifest.version,
            channel=manifest.channel,
            app_update_available=app_update,
            component_updates=tuple(selected),
        )

    def stage_component(self, component: UpdateComponent) -> Path:
        """Download one signed-manifest component and verify size and SHA-256."""
        final_path = self.staging_root / (
            f"{component.component_id}-{component.version}-{component.sha256[:12]}.package"
        )
        if final_path.exists():
            if (
                final_path.is_file()
                and final_path.stat().st_size == component.size_bytes
                and self._sha256(final_path) == component.sha256
            ):
                return final_path
            raise UpdateError("A conflicting file already exists in the update staging area.")

        temporary_path: Path | None = None
        digest = hashlib.sha256()
        total = 0
        try:
            with self._opener(component.url, timeout=self.timeout) as response:
                content_length = response.headers.get("Content-Length")
                if content_length is not None and int(content_length) != component.size_bytes:
                    raise UpdateError("Update response size does not match the signed manifest.")
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    prefix=".ai-editor-update-",
                    suffix=".part",
                    dir=self.staging_root,
                    delete=False,
                ) as temporary:
                    temporary_path = Path(temporary.name)
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > component.size_bytes:
                            raise UpdateError("Update download exceeded the signed file size.")
                        digest.update(chunk)
                        temporary.write(chunk)
                    temporary.flush()
                    os.fsync(temporary.fileno())
            if total != component.size_bytes:
                raise UpdateError("Update download is incomplete.")
            if digest.hexdigest() != component.sha256:
                raise UpdateError("Update SHA-256 verification failed.")
            if final_path.exists():
                raise UpdateError("Update package appeared in staging during download.")
            os.rename(temporary_path, final_path)
            temporary_path = None
            return final_path
        except (OSError, ValueError) as exc:
            if isinstance(exc, UpdateError):
                raise
            raise UpdateError("Update package could not be downloaded safely.") from exc
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
