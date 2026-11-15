"""Desktop-side license verification and entitlement policy."""

from .models import LicenseClaims, LicenseDecision, LicensePlan, LicenseState
from .verifier import LicenseVerificationError, LicenseVerifier

__all__ = [
    "LicenseClaims",
    "LicenseDecision",
    "LicensePlan",
    "LicenseState",
    "LicenseVerificationError",
    "LicenseVerifier",
]
