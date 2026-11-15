"""Activate a Premiere Bridge pairing from a verified signed license token."""

from __future__ import annotations

import time
from dataclasses import dataclass

from ..bridge_pairing import BridgeCredential, BridgeCredentialError, BridgeCredentialStore
from .verifier import LicenseVerificationError, LicenseVerifier


class BridgeLicenseActivationError(RuntimeError):
    """A signed license cannot authorize a new Bridge pairing."""


@dataclass(frozen=True)
class BridgeLicenseActivation:
    credential: BridgeCredential
    license_id: str
    plan: str
    expires_at: int
    billing_period_id: str


def activate_bridge_from_signed_token(
    token: str,
    *,
    verifier: LicenseVerifier,
    device_id: str,
    credential_store: BridgeCredentialStore,
    now: int | None = None,
) -> BridgeLicenseActivation:
    """Verify signature, device and current entitlement before rotating pairing.

    This function performs no network request. The caller must obtain a fresh
    signed token from its trusted licensing service when renewal/revocation
    status must be refreshed. It never treats the offline grace period as a
    new billing period and never accepts raw, unsigned claims.
    """
    if not isinstance(device_id, str) or len(device_id) < 8:
        raise BridgeLicenseActivationError("A valid installation device ID is required.")
    current_time = int(time.time()) if now is None else now
    try:
        claims = verifier.verify(token)
    except (LicenseVerificationError, TypeError, ValueError) as exc:
        raise BridgeLicenseActivationError("Signed license token could not be verified.") from exc

    decision = verifier.evaluate(
        token,
        device_id=device_id,
        now=current_time,
        online_verified=False,
    )
    if decision.state != "active" or not decision.can_start_jobs:
        raise BridgeLicenseActivationError(
            f"License does not authorize Bridge activation: {decision.reason}."
        )
    if current_time < claims.issued_at or current_time >= claims.expires_at:
        raise BridgeLicenseActivationError(
            "A current billing-period token is required; offline grace cannot rotate pairing."
        )

    try:
        credential = credential_store.activate_verified_license(claims)
    except BridgeCredentialError as exc:
        raise BridgeLicenseActivationError(
            "Verified license passed, but secure Bridge pairing could not be saved."
        ) from exc

    return BridgeLicenseActivation(
        credential=credential,
        license_id=claims.license_id,
        plan=claims.plan,
        expires_at=claims.expires_at,
        billing_period_id=f"{claims.issued_at}:{claims.expires_at}",
    )
