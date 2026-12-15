"""SQLite-backed one-trial-per-account registry for the licensing service."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .authority import LicenseAuthority


class TrialAlreadyUsedError(ValueError):
    """Raised when an account attempts to claim a second free trial."""


class TrialRegistry:
    """Server-side registry. The caller must authenticate account_id before use."""

    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.database_path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS trial_claims (
                    account_id TEXT PRIMARY KEY,
                    device_id TEXT NOT NULL,
                    started_at INTEGER NOT NULL
                )
                """
            )

    def has_claimed(self, account_id: str) -> bool:
        with sqlite3.connect(self.database_path) as connection:
            row = connection.execute(
                "SELECT 1 FROM trial_claims WHERE account_id = ?",
                (account_id,),
            ).fetchone()
        return row is not None

    def issue_trial(
        self,
        *,
        account_id: str,
        device_id: str,
        authority: LicenseAuthority,
        now: int | None = None,
    ) -> str:
        """Atomically claim and issue a single trial for the authenticated account."""
        clean_account = account_id.strip()
        clean_device = device_id.strip()
        if len(clean_account) < 3 or len(clean_device) < 8:
            raise ValueError("Authenticated account and device identifiers are required.")
        started_at = int(time.time()) if now is None else now
        connection = sqlite3.connect(self.database_path, timeout=10, isolation_level=None)
        try:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT 1 FROM trial_claims WHERE account_id = ?",
                (clean_account,),
            ).fetchone()
            if existing is not None:
                raise TrialAlreadyUsedError(
                    "This account has already claimed its three-day free trial."
                )
            connection.execute(
                """
                INSERT INTO trial_claims (account_id, device_id, started_at)
                VALUES (?, ?, ?)
                """,
                (clean_account, clean_device, started_at),
            )
            token = authority.issue_trial(
                account_id=clean_account,
                device_id=clean_device,
                now=started_at,
            )
            connection.execute("COMMIT")
            return token
        except Exception:
            if connection.in_transaction:
                connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()
