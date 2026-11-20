"""Apply the documented migrations to a disposable PostgreSQL database and verify the schema."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = (
    "0001_initial_schema.sql",
    "0002_cloud_task_result.sql",
    "002_worker_task_leases.sql",
    "0003_staff_roles_and_audit.sql",
    "0004_support_conversations.sql",
    "0005_auth_rate_limits.sql",
    "0006_restrict_rls_auto_enable_rpc.sql",
    "0007_desktop_error_reports.sql",
)

EXPECTED_COLUMNS = {
    "users": {"id", "email", "role"},
    "cloud_tasks": {"id", "result", "lease_expires_at"},
    "admin_audit_events": {"id", "actor_user_id", "action", "created_at"},
    "support_conversations": {"id", "user_id", "status", "updated_at"},
    "support_messages": {"id", "conversation_id", "sender_user_id", "body"},
    "auth_rate_limits": {"key_hash", "window_started_at", "request_count"},
    "error_reports": {
        "id", "user_id", "app_version", "platform", "error_code",
        "safe_message", "action", "fingerprint", "created_at",
    },
}


def main() -> None:
    dsn = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    if not dsn:
        raise SystemExit("MIGRATION_TEST_DATABASE_URL is required")

    with psycopg.connect(dsn, autocommit=False) as connection:
        for filename in MIGRATIONS:
            migration_path = ROOT / "migrations" / filename
            # utf-8-sig safely handles the BOM present in two existing SQL files.
            migration_sql = migration_path.read_text(encoding="utf-8-sig")
            with connection.transaction():
                connection.execute(migration_sql, prepare=False)
            print(f"APPLIED {filename}")

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                """
            )
            columns: dict[str, set[str]] = {}
            for table_name, column_name in cursor.fetchall():
                columns.setdefault(table_name, set()).add(column_name)

            for table_name, required in EXPECTED_COLUMNS.items():
                missing = required - columns.get(table_name, set())
                if missing:
                    raise AssertionError(
                        f"{table_name} is missing columns: {sorted(missing)}"
                    )

            cursor.execute(
                """
                SELECT conname
                FROM pg_constraint
                WHERE connamespace = 'public'::regnamespace
                """
            )
            constraints = {row[0] for row in cursor.fetchall()}
            required_constraints = {
                "ck_users_role",
                "ck_support_conversations_status",
            }
            missing_constraints = required_constraints - constraints
            if missing_constraints:
                raise AssertionError(
                    f"Missing constraints: {sorted(missing_constraints)}"
                )

            cursor.execute(
                """
                SELECT indexname
                FROM pg_indexes
                WHERE schemaname = 'public'
                """
            )
            indexes = {row[0] for row in cursor.fetchall()}
            required_indexes = {
                "ix_cloud_tasks_lease_expires_at",
                "ix_users_role",
                "ix_support_conversations_updated_at",
                "ix_auth_rate_limits_window_started_at",
                "ix_error_reports_user_id",
                "ix_error_reports_created_at",
                "ix_error_reports_fingerprint",
            }
            missing_indexes = required_indexes - indexes
            if missing_indexes:
                raise AssertionError(f"Missing indexes: {sorted(missing_indexes)}")

        connection.commit()

    print("PASS: all migrations applied in documented order; schema verified")


if __name__ == "__main__":
    main()
