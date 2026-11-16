# Database migrations

Apply migrations to the configured PostgreSQL database before deploying the matching API version. Production startup deliberately does not create or mutate schema.

## Brand-new database

For a new Supabase project with an empty database, apply these files exactly once in this order:

1. `0001_initial_schema.sql` creates the base tables used by the API.
2. `0002_cloud_task_result.sql` adds the JSON metadata result column to `cloud_tasks`.
3. `002_worker_task_leases.sql` adds worker lease expiry metadata.
4. `0003_staff_roles_and_audit.sql` adds the server-controlled user role and staff audit log.
5. `0004_support_conversations.sql` creates support conversation/message tables and their indexes.
6. `0005_auth_rate_limits.sql` creates the shared PostgreSQL-backed authentication rate-limit table.
7. `0006_restrict_rls_auto_enable_rpc.sql` revokes direct API-role execution of the Supabase `rls_auto_enable()` SECURITY DEFINER function when it exists.
8. `0007_desktop_error_reports.sql` creates the privacy-filtered desktop diagnostics inbox.

## Existing database

Do not run `0001_initial_schema.sql` against an existing database. Back up the database first, inspect its current schema, and apply only the additive migrations that have not already been applied. Record each applied migration so it is never run twice.

The two historical `0002/002` filenames use inconsistent zero-padding; both are separate migrations and must be applied once. The required dependency order is listed above, not lexicographic filename order.

Fresh development SQLite databases receive the current schema from SQLAlchemy metadata. Existing development SQLite databases receive selected additive changes through the development-only schema initializer. Production startup intentionally skips that initializer.

Never promote a staff account through a public API. Verify the account email first, then assign `staff` or `admin` through a controlled database operation with direct database access. Do not store or commit database credentials in the repository.
