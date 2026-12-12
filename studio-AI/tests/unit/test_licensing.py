from __future__ import annotations

import json
from pathlib import Path

import pytest
from backend.licensing.authority import (
    LicenseAuthority,
    LicenseIssuanceError,
    load_ed25519_private_key,
)
from backend.licensing.subscription_registry import (
    SubscriptionRegistry,
    SubscriptionRegistryError,
)
from backend.licensing.trial_registry import TrialAlreadyUsedError, TrialRegistry
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from wedding_editor.licensing.models import (
    OFFLINE_PAID_GRACE_SECONDS,
    TRIAL_DURATION_SECONDS,
)
from wedding_editor.licensing.verifier import LicenseVerificationError, LicenseVerifier


@pytest.fixture
def authority_and_verifier() -> tuple[LicenseAuthority, LicenseVerifier]:
    private_key = Ed25519PrivateKey.generate()
    authority = LicenseAuthority(private_key, key_id="test-key-1")
    verifier = LicenseVerifier({"test-key-1": authority.public_key_bytes()})
    return authority, verifier


def test_server_issues_exactly_three_day_trial_and_client_verifies_it(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-001",
        device_id="device-install-001",
        now=1_800_000_000,
    )
    claims = verifier.verify(token)
    assert claims.plan == "trial"
    assert claims.expires_at - claims.issued_at == TRIAL_DURATION_SECONDS
    decision = verifier.evaluate(
        token,
        device_id="device-install-001",
        now=1_800_000_001,
        online_verified=True,
    )
    assert decision.state == "active"
    assert decision.can_open_projects is True
    assert decision.can_start_jobs is True
    assert decision.can_export is True


def test_offline_valid_token_allows_work_until_signed_expiry(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-002",
        device_id="device-install-002",
        now=1_800_000_000,
    )
    decision = verifier.evaluate(
        token,
        device_id="device-install-002",
        now=1_800_000_001,
        online_verified=False,
    )
    assert decision.state == "active"
    assert decision.can_open_projects is True
    assert decision.can_start_jobs is True
    assert decision.can_export is True
    assert decision.online_verified is False
    assert decision.reason == "offline_entitlement_valid"


def test_expired_subscription_never_blocks_existing_project_access(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-003",
        device_id="device-install-003",
        now=1_800_000_000,
    )
    decision = verifier.evaluate(
        token,
        device_id="device-install-003",
        now=1_800_000_000 + TRIAL_DURATION_SECONDS,
        online_verified=True,
    )
    assert decision.state == "expired"
    assert decision.can_open_projects is True
    assert decision.can_start_jobs is False
    assert decision.can_export is False


@pytest.mark.parametrize("elapsed", [0, 1, OFFLINE_PAID_GRACE_SECONDS - 1])
def test_paid_subscription_allows_offline_work_during_three_day_grace(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier], elapsed: int
) -> None:
    authority, verifier = authority_and_verifier
    issued_at = 1_800_000_000
    expires_at = issued_at + 30 * 24 * 60 * 60
    token = authority.issue_paid_entitlement(
        account_id="paid-account-003",
        device_id="paid-device-003",
        plan="monthly",
        issued_at=issued_at,
        expires_at=expires_at,
        payment_reference="verified-payment-003",
    )
    decision = verifier.evaluate(
        token,
        device_id="paid-device-003",
        now=expires_at + elapsed,
        online_verified=False,
    )
    assert decision.state == "active"
    assert decision.reason == "offline_grace_period"
    assert decision.can_start_jobs is True
    assert decision.can_export is True
    assert decision.expires_at == expires_at


def test_paid_subscription_expires_at_end_of_three_day_offline_grace(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    issued_at = 1_800_000_000
    expires_at = issued_at + 30 * 24 * 60 * 60
    token = authority.issue_paid_entitlement(
        account_id="paid-account-004",
        device_id="paid-device-004",
        plan="yearly",
        issued_at=issued_at,
        expires_at=expires_at,
        payment_reference="verified-payment-004",
    )
    decision = verifier.evaluate(
        token,
        device_id="paid-device-004",
        now=expires_at + OFFLINE_PAID_GRACE_SECONDS,
        online_verified=False,
    )
    assert decision.state == "expired"
    assert decision.can_start_jobs is False
    assert decision.can_export is False


def test_online_verification_does_not_grant_paid_offline_grace(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    issued_at = 1_800_000_000
    expires_at = issued_at + 30 * 24 * 60 * 60
    token = authority.issue_paid_entitlement(
        account_id="paid-account-005",
        device_id="paid-device-005",
        plan="monthly",
        issued_at=issued_at,
        expires_at=expires_at,
        payment_reference="verified-payment-005",
    )
    decision = verifier.evaluate(
        token,
        device_id="paid-device-005",
        now=expires_at + 60,
        online_verified=True,
    )
    assert decision.state == "expired"
    assert decision.can_start_jobs is False
    assert decision.can_export is False


def test_token_is_bound_to_one_installation(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-004",
        device_id="device-install-004",
        now=1_800_000_000,
    )
    decision = verifier.evaluate(
        token,
        device_id="different-device-install",
        now=1_800_000_001,
        online_verified=True,
    )
    assert decision.state == "device_mismatch"
    assert decision.can_start_jobs is False


def test_tampered_signature_is_rejected(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-005",
        device_id="device-install-005",
        now=1_800_000_000,
    )
    envelope = json.loads(token)
    signature = envelope["signature"]
    envelope["signature"] = ("A" if signature[0] != "A" else "B") + signature[1:]
    tampered = json.dumps(envelope)
    with pytest.raises(LicenseVerificationError):
        verifier.verify(tampered)
    assert (
        verifier.evaluate(
            tampered,
            device_id="device-install-005",
            now=1_800_000_001,
            online_verified=True,
        ).state
        == "invalid"
    )


def test_unknown_signing_key_is_rejected(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, _ = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-006",
        device_id="device-install-006",
        now=1_800_000_000,
    )
    verifier = LicenseVerifier({"different-key": b"x" * 32})
    with pytest.raises(LicenseVerificationError, match="Unknown"):
        verifier.verify(token)


def test_missing_token_requires_activation(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    _, verifier = authority_and_verifier
    decision = verifier.evaluate(None, device_id="device-install-007", now=1_800_000_001)
    assert decision.state == "not_activated"
    assert decision.can_open_projects is True
    assert decision.can_start_jobs is False


def test_system_clock_before_issue_time_fails_closed(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    token = authority.issue_trial(
        account_id="account-008",
        device_id="device-install-008",
        now=1_800_000_000,
    )
    decision = verifier.evaluate(
        token,
        device_id="device-install-008",
        now=1_799_000_000,
        online_verified=True,
    )
    assert decision.state == "invalid"
    assert decision.reason == "system_clock_before_issue_time"


def test_server_registry_allows_only_one_trial_per_account(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = TrialRegistry(tmp_path / "server" / "licenses.sqlite3")
    token = registry.issue_trial(
        account_id="verified-account-009",
        device_id="device-install-009",
        authority=authority,
        now=1_800_000_000,
    )
    assert verifier.verify(token).plan == "trial"
    assert registry.has_claimed("verified-account-009")
    with pytest.raises(TrialAlreadyUsedError, match="already claimed"):
        registry.issue_trial(
            account_id="verified-account-009",
            device_id="new-device-install-009",
            authority=authority,
            now=1_800_000_100,
        )


def test_different_account_can_claim_its_own_trial(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = TrialRegistry(tmp_path / "licenses.sqlite3")
    first = registry.issue_trial(
        account_id="account-010",
        device_id="device-install-010",
        authority=authority,
        now=1_800_000_000,
    )
    second = registry.issue_trial(
        account_id="account-011",
        device_id="device-install-011",
        authority=authority,
        now=1_800_000_000,
    )
    assert verifier.verify(first).account_id == "account-010"
    assert verifier.verify(second).account_id == "account-011"


@pytest.mark.parametrize("plan", ["monthly", "yearly"])
def test_paid_entitlements_require_payment_reference_and_signed_expiry(
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
    plan: str,
) -> None:
    authority, verifier = authority_and_verifier
    with pytest.raises(LicenseIssuanceError, match="payment reference"):
        authority.issue_paid_entitlement(
            account_id="paid-account",
            device_id="device-paid-001",
            plan=plan,  # type: ignore[arg-type]
            issued_at=1_800_000_000,
            expires_at=1_802_592_000,
            payment_reference="",
        )
    token = authority.issue_paid_entitlement(
        account_id="paid-account",
        device_id="device-paid-001",
        plan=plan,  # type: ignore[arg-type]
        issued_at=1_800_000_000,
        expires_at=1_802_592_000,
        payment_reference="verified-payment-123",
    )
    claims = verifier.verify(token)
    assert claims.plan == plan
    assert claims.expires_at == 1_802_592_000


def test_trial_registry_rolls_back_if_signing_fails(tmp_path: Path) -> None:
    class BrokenAuthority:
        def issue_trial(self, **_kwargs: object) -> str:
            raise RuntimeError("signing unavailable")

    registry = TrialRegistry(tmp_path / "rollback.sqlite3")
    with pytest.raises(RuntimeError, match="signing unavailable"):
        registry.issue_trial(
            account_id="account-rollback",
            device_id="device-rollback-001",
            authority=BrokenAuthority(),  # type: ignore[arg-type]
            now=1_800_000_000,
        )
    assert registry.has_claimed("account-rollback") is False


def test_private_key_loader_rejects_non_ed25519_key(tmp_path: Path) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "wrong-key.pem"
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    with pytest.raises(LicenseIssuanceError, match="Ed25519"):
        load_ed25519_private_key(path)


def test_paid_subscription_has_unique_account_bound_activation_key(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-001",
        plan="monthly",
        expires_at=1_802_592_000,
        payment_reference="verified-payment-001",
        max_devices=1,
        now=1_800_000_000,
    )
    assert issued.activation_key.startswith("KP-")
    assert len(issued.activation_key.replace("-", "")) == 27
    token = registry.activate(
        activation_key=issued.activation_key,
        account_id="subscriber-001",
        device_id="device-subscriber-001",
        authority=authority,
        now=1_800_000_100,
    )
    claims = verifier.verify(token)
    assert claims.account_id == "subscriber-001"
    assert claims.device_id == "device-subscriber-001"
    assert claims.plan == "monthly"


def test_shared_activation_key_cannot_be_used_by_another_account(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, _ = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-owner",
        plan="yearly",
        expires_at=1_831_536_000,
        payment_reference="verified-payment-002",
        max_devices=1,
        now=1_800_000_000,
    )
    with pytest.raises(SubscriptionRegistryError, match="another account"):
        registry.activate(
            activation_key=issued.activation_key,
            account_id="different-account",
            device_id="device-attacker-001",
            authority=authority,
            now=1_800_000_100,
        )


def test_subscription_device_seat_limit_blocks_shared_key_reuse(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, _ = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-seat",
        plan="monthly",
        expires_at=1_802_592_000,
        payment_reference="verified-payment-003",
        max_devices=1,
        now=1_800_000_000,
    )
    registry.activate(
        activation_key=issued.activation_key,
        account_id="subscriber-seat",
        device_id="device-seat-001",
        authority=authority,
        now=1_800_000_100,
    )
    with pytest.raises(SubscriptionRegistryError, match="seats are in use"):
        registry.activate(
            activation_key=issued.activation_key,
            account_id="subscriber-seat",
            device_id="device-seat-002",
            authority=authority,
            now=1_800_000_200,
        )


def test_admin_can_deactivate_old_device_and_release_activation_seat(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-device",
        plan="monthly",
        expires_at=1_802_592_000,
        payment_reference="verified-payment-004",
        max_devices=1,
        now=1_800_000_000,
    )
    registry.activate(
        activation_key=issued.activation_key,
        account_id="subscriber-device",
        device_id="device-old-001",
        authority=authority,
        now=1_800_000_100,
    )
    assert registry.deactivate_device(
        subscription_id=issued.subscription_id,
        device_id="device-old-001",
    )
    token = registry.activate(
        activation_key=issued.activation_key,
        account_id="subscriber-device",
        device_id="device-new-001",
        authority=authority,
        now=1_800_000_200,
    )
    assert verifier.verify(token).device_id == "device-new-001"


def test_admin_revocation_blocks_future_device_activations(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, _ = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-revoke",
        plan="yearly",
        expires_at=1_831_536_000,
        payment_reference="verified-payment-005",
        max_devices=2,
        now=1_800_000_000,
    )
    assert registry.revoke_subscription(issued.subscription_id)
    with pytest.raises(SubscriptionRegistryError, match="revoked"):
        registry.activate(
            activation_key=issued.activation_key,
            account_id="subscriber-revoke",
            device_id="device-revoked-001",
            authority=authority,
            now=1_800_000_100,
        )


def test_admin_subscription_list_never_exposes_plaintext_activation_key(
    tmp_path: Path,
) -> None:
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-admin",
        plan="monthly",
        expires_at=1_802_592_000,
        payment_reference="verified-payment-006",
        max_devices=1,
        now=1_800_000_000,
    )
    rows = registry.list_subscriptions()
    assert len(rows) == 1
    assert rows[0]["subscription_id"] == issued.subscription_id
    assert "activation_key" not in rows[0]
    assert "activation_key_hash" not in rows[0]
    assert registry.list_devices(issued.subscription_id) == ()


def test_paid_subscription_rejects_missing_payment_or_invalid_device_limit(
    tmp_path: Path,
) -> None:
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    with pytest.raises(SubscriptionRegistryError, match="payment"):
        registry.create_paid_subscription(
            account_id="subscriber-invalid",
            plan="monthly",
            expires_at=1_802_592_000,
            payment_reference="",
            max_devices=1,
            now=1_800_000_000,
        )
    with pytest.raises(SubscriptionRegistryError, match="Device limit"):
        registry.create_paid_subscription(
            account_id="subscriber-invalid",
            plan="monthly",
            expires_at=1_802_592_000,
            payment_reference="verified-payment-007",
            max_devices=0,
            now=1_800_000_000,
        )


def test_admin_key_rotation_invalidates_previous_activation_code(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "subscriptions.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-rotate",
        plan="monthly",
        expires_at=1_802_592_000,
        payment_reference="verified-payment-rotate",
        max_devices=1,
        now=1_800_000_000,
    )
    replacement = registry.rotate_activation_key(issued.subscription_id)
    assert replacement != issued.activation_key
    with pytest.raises(SubscriptionRegistryError, match="not found"):
        registry.activate(
            activation_key=issued.activation_key,
            account_id="subscriber-rotate",
            device_id="device-rotate-001",
            authority=authority,
            now=1_800_000_100,
        )
    token = registry.activate(
        activation_key=replacement,
        account_id="subscriber-rotate",
        device_id="device-rotate-001",
        authority=authority,
        now=1_800_000_100,
    )
    assert verifier.verify(token).account_id == "subscriber-rotate"


def test_activation_key_rejects_non_ascii_input(tmp_path: Path) -> None:
    registry = SubscriptionRegistry(tmp_path / "unused.sqlite3")
    with pytest.raises(SubscriptionRegistryError, match="format"):
        registry._key_hash("KP-?????-00000-00000-00000-00000")


def test_subscription_supports_addon_slots_and_credit_carryover(
    tmp_path: Path,
    authority_and_verifier: tuple[LicenseAuthority, LicenseVerifier],
) -> None:
    authority, verifier = authority_and_verifier
    registry = SubscriptionRegistry(tmp_path / "slots.sqlite3")
    issued = registry.create_paid_subscription(
        account_id="subscriber-slots",
        plan="yearly",
        expires_at=1_831_536_000,
        payment_reference="pay-yearly-19",
        max_devices=2,
        now=1_800_000_000,
    )
    assert registry.grant_addon_slots(issued.subscription_id, addon_packages=2) == 9
    assert registry.grant_addon_slots(issued.subscription_id, addon_packages=5) == 12
    selected = registry.set_selected_features(
        issued.subscription_id,
        account_id="subscriber-slots",
        feature_ids=["profile.wedding", "engine.multicam_sync", "engine.creative_memory"],
    )
    assert len(selected) == 3
    assert registry.adjust_ai_credits(issued.subscription_id, delta=100) == 100
    assert registry.adjust_ai_credits(issued.subscription_id, delta=-15) == 85
    token = registry.activate(
        activation_key=issued.activation_key,
        account_id="subscriber-slots",
        device_id="device-slots-001",
        authority=authority,
        now=1_800_000_100,
    )
    decision = verifier.evaluate(token, device_id="device-slots-001", now=1_800_000_105)
    assert decision.max_slots == 12
    assert decision.ai_credits_remaining == 85
    assert "engine.creative_memory" in decision.features
