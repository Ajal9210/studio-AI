"""Signed update manifest verification and safe package staging."""

from .client import build_update_manager, load_update_public_keys, read_signed_manifest
from .manager import UpdateError, UpdateManager, default_staging_root
from .models import UpdateComponent, UpdateManifest, UpdatePlan
from .verifier import UpdateManifestVerifier

__all__ = [
    "UpdateComponent",
    "UpdateError",
    "UpdateManager",
    "UpdateManifest",
    "UpdateManifestVerifier",
    "UpdatePlan",
    "build_update_manager",
    "default_staging_root",
    "load_update_public_keys",
    "read_signed_manifest",
]
