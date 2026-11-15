"""Signed update manifest verification and safe package staging."""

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
    "default_staging_root",
]
