"""Server-side subscription, activation-key and device-seat registry.

All methods are service primitives. The future HTTP layer must authenticate
subscriber requests and restrict administrative methods to staff accounts.
Only activation-key hashes are stored; the plaintext key is returned once.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .authority import LicenseAuthority

PaidPlan = Literal["monthly", "yearly"]
_KEY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_KEY_GROUP_LENGTH = 5
_KEY_GROUPS = 5


class SubscriptionRegistryError(ValueError):
    """Raised when subscription or device activation rules are violated."""


@dataclass(frozen=True, slots=True)
class IssuedSubscription:
    subscription_id: str
    account_id: str
    plan: PaidPlan
    expires_at: int
    max_devices: int
    activation_key: str


@dataclass(frozen=True, slots=True)
class ActiveDevice:
    subscription_id: str
    device_id: str
    activated_at: int
    last_seen_at: int


class SubscriptionRegistry:
    """SQLite registry for unique activation codes and device activations."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS subscriptions (
                    subscription_id TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL,
                    plan TEXT NOT NULL CHECK (plan IN ('monthly', 'yearly')),
                    activation_key_hash TEXT NOT NULL UNIQUE,
                    expires_at INTEGER NOT NULL,
                    max_devices INTEGER NOT NULL CHECK (max_devices BETWEEN 1 AND 10),
                    payment_reference TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('active', 'revoked')),
                    created_at INTEGER NOT NULL,
                    max_slots INTEGER NOT NULL DEFAULT 3 CHECK (max_slots BETWEEN 3 AND 12),
                    selected_features_json TEXT NOT NULL DEFAULT '[]',
                    ai_credits_remaining INTEGER NOT NULL DEFAULT 0
                        CHECK (ai_credits_remaining >= 0)
                );
                CREATE INDEX IF NOT EXISTS idx_subscriptions_account
                    ON subscriptions(account_id);
                CREATE TABLE IF NOT EXISTS subscription_devices (
                    subscription_id TEXT NOT NULL,
                    device_id TEXT NOT NULL,
                    activated_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('active', 'deactivated')),
                    PRIMARY KEY (subscription_id, device_id),
                    FOREIGN KEY (subscription_id)
                        REFERENCES subscriptions(subscription_id)
                );
                """
            )
            cols = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(subscriptions)").fetchall()
            }
            if "max_slots" not in cols:
                connection.execute(
                    "ALTER TABLE subscriptions ADD COLUMN max_slots INTEGER NOT NULL DEFAULT 3"
                )
            if "selected_features_json" not in cols:
                connection.execute(
                    "ALTER TABLE subscriptions ADD COLUMN "
                    "selected_features_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "ai_credits_remaining" not in cols:
                connection.execute(
                    "ALTER TABLE subscriptions ADD COLUMN "
                    "ai_credits_remaining INTEGER NOT NULL DEFAULT 0"
                )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.database_path,
            timeout=10,
            isolation_level=None,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _normalize_key(activation_key: str) -> str:
        normalized = "".join(
            character for character in activation_key.upper() if character.isalnum()
        )
        expected = rf"^KP[A-Z0-9]{{{_KEY_GROUP_LENGTH * _KEY_GROUPS}}}$"
        if not re.fullmatch(expected, normalized):
            raise SubscriptionRegistryError("Activation key format is invalid.")
        return normalized

    @classmethod
    def _key_hash(cls, activation_key: str) -> str:
        normalized = cls._normalize_key(activation_key)
        return hashlib.sha256(normalized.encode("ascii")).hexdigest()

    @staticmethod
    def _new_activation_key() -> str:
        groups = [
            "".join(secrets.choice(_KEY_ALPHABET) for _ in range(_KEY_GROUP_LENGTH))
            for _ in range(_KEY_GROUPS)
        ]
        return "KP-" + "-".join(groups)

    def create_paid_subscription(
        self,
        *,
        account_id: str,
        plan: PaidPlan,
        expires_at: int,
        payment_reference: str,
        max_devices: int,
        now: int | None = None,
    ) -> IssuedSubscription:
        """Admin-only: create a paid subscription and return a one-time-visible key."""
        clean_account = account_id.strip()
        clean_payment = payment_reference.strip()
        created_at = int(time.time()) if now is None else now
        if len(clean_account) < 3 or len(clean_account) > 200:
            raise SubscriptionRegistryError("A verified subscriber account is required.")
        if plan not in {"monthly", "yearly"}:
            raise SubscriptionRegistryError("Only monthly and yearly subscriptions are supported.")
        if not clean_payment:
            raise SubscriptionRegistryError("A verified payment reference is required.")
        if expires_at <= created_at:
            raise SubscriptionRegistryError("Subscription expiry must be in the future.")
        if isinstance(max_devices, bool) or not 1 <= max_devices <= 10:
            raise SubscriptionRegistryError("Device limit must be between 1 and 10.")

        subscription_id = uuid.uuid4().hex
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            for _attempt in range(5):
                activation_key = self._new_activation_key()
                key_hash = self._key_hash(activation_key)
                try:
                    connection.execute(
                        """
                        INSERT INTO subscriptions (
                            subscription_id, account_id, plan, activation_key_hash,
                            expires_at, max_devices, payment_reference, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)
                        """,
                        (
                            subscription_id,
                            clean_account,
                            plan,
                            key_hash,
                            expires_at,
                            max_devices,
                            clean_payment,
                            created_at,
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    if "activation_key_hash" in str(exc):
                        continue
                    raise
                connection.execute("COMMIT")
                return IssuedSubscription(
                    subscription_id=subscription_id,
                    account_id=clean_account,
                    plan=plan,
                    expires_at=expires_at,
                    max_devices=max_devices,
                    activation_key=activation_key,
                )
            raise SubscriptionRegistryError("Could not generate a unique activation key.")
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def rotate_activation_key(self, subscription_id: str) -> str:
        """Admin-only: invalidate the previous key and issue a replacement once."""
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM subscriptions WHERE subscription_id = ?",
                (subscription_id,),
            ).fetchone()
            if row is None:
                raise SubscriptionRegistryError("Subscription was not found.")
            if row["status"] != "active":
                raise SubscriptionRegistryError("A revoked subscription cannot rotate its key.")
            for _attempt in range(5):
                new_key = self._new_activation_key()
                try:
                    cursor = connection.execute(
                        """
                        UPDATE subscriptions SET activation_key_hash = ?
                        WHERE subscription_id = ?
                        """,
                        (self._key_hash(new_key), subscription_id),
                    )
                except sqlite3.IntegrityError as exc:
                    if "activation_key_hash" in str(exc):
                        continue
                    raise
                if cursor.rowcount != 1:
                    raise SubscriptionRegistryError("Subscription was not found.")
                connection.execute("COMMIT")
                return new_key
            raise SubscriptionRegistryError("Could not generate a unique replacement key.")
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def activate(
        self,
        *,
        activation_key: str,
        account_id: str,
        device_id: str,
        authority: LicenseAuthority,
        now: int | None = None,
    ) -> str:
        """Activate a key for its bound account and one available device seat."""
        clean_account = account_id.strip()
        clean_device = device_id.strip()
        if len(clean_account) < 3 or len(clean_device) < 8:
            raise SubscriptionRegistryError("Authenticated account and device IDs are required.")
        key_hash = self._key_hash(activation_key)
        current_time = int(time.time()) if now is None else now
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            subscription = connection.execute(
                "SELECT * FROM subscriptions WHERE activation_key_hash = ?",
                (key_hash,),
            ).fetchone()
            if subscription is None:
                raise SubscriptionRegistryError("Activation key was not found.")
            if subscription["account_id"] != clean_account:
                raise SubscriptionRegistryError("Activation key belongs to another account.")
            if subscription["status"] != "active":
                raise SubscriptionRegistryError("This subscription has been revoked.")
            if current_time >= subscription["expires_at"]:
                raise SubscriptionRegistryError("This subscription has expired.")

            existing = connection.execute(
                """
                SELECT status FROM subscription_devices
                WHERE subscription_id = ? AND device_id = ?
                """,
                (subscription["subscription_id"], clean_device),
            ).fetchone()
            if existing is None or existing["status"] != "active":
                active_count = connection.execute(
                    """
                    SELECT COUNT(*) FROM subscription_devices
                    WHERE subscription_id = ? AND status = 'active'
                    """,
                    (subscription["subscription_id"],),
                ).fetchone()[0]
                if active_count >= subscription["max_devices"]:
                    raise SubscriptionRegistryError(
                        "All device seats are in use. Deactivate a device or contact support."
                    )
                connection.execute(
                    """
                    INSERT INTO subscription_devices (
                        subscription_id, device_id, activated_at, last_seen_at, status
                    ) VALUES (?, ?, ?, ?, 'active')
                    ON CONFLICT(subscription_id, device_id) DO UPDATE SET
                        activated_at = excluded.activated_at,
                        last_seen_at = excluded.last_seen_at,
                        status = 'active'
                    """,
                    (
                        subscription["subscription_id"],
                        clean_device,
                        current_time,
                        current_time,
                    ),
                )
            else:
                connection.execute(
                    """
                    UPDATE subscription_devices SET last_seen_at = ?
                    WHERE subscription_id = ? AND device_id = ?
                    """,
                    (current_time, subscription["subscription_id"], clean_device),
                )

            raw_features = json.loads(subscription["selected_features_json"] or "[]")
            features = tuple(str(x) for x in raw_features) if isinstance(raw_features, list) else ()
            token = authority.issue_paid_entitlement(
                account_id=clean_account,
                device_id=clean_device,
                plan=subscription["plan"],
                issued_at=current_time,
                expires_at=subscription["expires_at"],
                payment_reference=subscription["payment_reference"],
                features=features,
                max_slots=int(subscription["max_slots"]),
                ai_credits_remaining=int(subscription["ai_credits_remaining"]),
                ai_credits_carryover=True,
            )
            connection.execute("COMMIT")
            return token
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def deactivate_device(
        self,
        *,
        subscription_id: str,
        device_id: str,
    ) -> bool:
        """Admin/support action: release a device seat without deleting its history."""
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE subscription_devices SET status = 'deactivated'
                WHERE subscription_id = ? AND device_id = ? AND status = 'active'
                """,
                (subscription_id, device_id),
            )
        return cursor.rowcount == 1

    def revoke_subscription(self, subscription_id: str) -> bool:
        """Admin-only: revoke the subscription and all current device activations."""
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                "UPDATE subscriptions SET status = 'revoked' WHERE subscription_id = ?",
                (subscription_id,),
            )
            if cursor.rowcount == 1:
                connection.execute(
                    """
                    UPDATE subscription_devices SET status = 'deactivated'
                    WHERE subscription_id = ? AND status = 'active'
                    """,
                    (subscription_id,),
                )
            connection.execute("COMMIT")
            return cursor.rowcount == 1
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def list_subscriptions(self) -> tuple[dict[str, object], ...]:
        """Admin-only read model. Never returns plaintext activation keys."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT s.subscription_id, s.account_id, s.plan, s.expires_at,
                       s.max_devices, s.status, s.created_at, s.payment_reference,
                       COUNT(CASE WHEN d.status = 'active' THEN 1 END) AS active_devices
                FROM subscriptions AS s
                LEFT JOIN subscription_devices AS d
                    ON d.subscription_id = s.subscription_id
                GROUP BY s.subscription_id
                ORDER BY s.created_at DESC
                """
            ).fetchall()
        return tuple(dict(row) for row in rows)

    def list_devices(self, subscription_id: str) -> tuple[ActiveDevice, ...]:
        """Admin-only device history for one subscription."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT subscription_id, device_id, activated_at, last_seen_at
                FROM subscription_devices
                WHERE subscription_id = ?
                ORDER BY activated_at
                """,
                (subscription_id,),
            ).fetchall()
        return tuple(ActiveDevice(**dict(row)) for row in rows)

    def grant_addon_slots(self, subscription_id: str, *, addon_packages: int = 1) -> int:
        """Attach +3 slots per add-on package up to 12 maximum capability slots."""
        if addon_packages < 1:
            raise SubscriptionRegistryError("At least one add-on package is required.")
        with self._connect() as connection:
            row = connection.execute(
                "SELECT max_slots, status FROM subscriptions WHERE subscription_id = ?",
                (subscription_id,),
            ).fetchone()
            if row is None:
                raise SubscriptionRegistryError("Subscription was not found.")
            if row["status"] != "active":
                raise SubscriptionRegistryError("Inactive subscriptions cannot add slots.")
            new_slots = min(12, int(row["max_slots"]) + addon_packages * 3)
            connection.execute(
                "UPDATE subscriptions SET max_slots = ? WHERE subscription_id = ?",
                (new_slots, subscription_id),
            )
        return new_slots

    def set_selected_features(
        self,
        subscription_id: str,
        *,
        account_id: str,
        feature_ids: list[str] | tuple[str, ...],
    ) -> tuple[str, ...]:
        """Store subscriber-selected capability IDs within active slot limits."""
        clean = tuple(dict.fromkeys(str(f).strip() for f in feature_ids if str(f).strip()))
        with self._connect() as connection:
            row = connection.execute(
                "SELECT account_id, max_slots, status FROM subscriptions WHERE subscription_id = ?",
                (subscription_id,),
            ).fetchone()
            if row is None:
                raise SubscriptionRegistryError("Subscription was not found.")
            if row["account_id"] != account_id.strip():
                raise SubscriptionRegistryError("Subscription belongs to another account.")
            if row["status"] != "active":
                raise SubscriptionRegistryError("Subscription is not active.")
            if len(clean) > int(row["max_slots"]):
                raise SubscriptionRegistryError(
                    f"Cannot select more than {row['max_slots']} features."
                )
            connection.execute(
                "UPDATE subscriptions SET selected_features_json = ? WHERE subscription_id = ?",
                (json.dumps(list(clean)), subscription_id),
            )
        return clean

    def adjust_ai_credits(self, subscription_id: str, *, delta: int) -> int:
        """Add or consume AI credits with non-negative enforcement and carry-over."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT ai_credits_remaining FROM subscriptions WHERE subscription_id = ?",
                (subscription_id,),
            ).fetchone()
            if row is None:
                raise SubscriptionRegistryError("Subscription was not found.")
            updated = int(row["ai_credits_remaining"]) + int(delta)
            if updated < 0:
                raise SubscriptionRegistryError("Insufficient AI credits remaining.")
            connection.execute(
                "UPDATE subscriptions SET ai_credits_remaining = ? WHERE subscription_id = ?",
                (updated, subscription_id),
            )
        return updated
