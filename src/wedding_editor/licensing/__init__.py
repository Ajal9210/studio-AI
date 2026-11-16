"""Desktop-side license verification and entitlement policy."""

from .bridge_activation import (
    BridgeLicenseActivation,
    BridgeLicenseActivationError,
    activate_bridge_from_signed_token,
)
from .models import LicenseClaims, LicenseDecision, LicensePlan, LicenseState
from .verifier import LicenseVerificationError, LicenseVerifier

__all__ = [
    "BridgeLicenseActivation",
    "BridgeLicenseActivationError",
    "LicenseClaims",
    "LicenseDecision",
    "LicensePlan",
    "LicenseState",
    "LicenseVerificationError",
    "LicenseVerifier",
    "activate_bridge_from_signed_token",
]
