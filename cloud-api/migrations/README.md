# Database migrations

Apply migrations to the configured production database before deploying the matching API version. Back up the database first and record each applied migration. Production startup deliberately does not mutate schema.

Apply these additive migrations to an existing database in order:
1. `0002_cloud_task_result.sql` adds the JSON metadata result column to `cloud_tasks`.
2. `002_worker_task_leases.sql` adds worker lease expiry metadata.
3. `0003_staff_roles_and_audit.sql` adds the server-controlled user role and staff audit log.
4. `0004_support_conversations.sql` creates support conversation/message tables and their indexes. Apply it before deploying the support inbox API.

The two historical `0002/002` filenames use inconsistent zero-padding; both are separate migrations and must be applied once. Fresh development SQLite databases receive the current schema from SQLAlchemy metadata. Existing development SQLite databases receive the role column through the development-only additive schema initializer.

Never promote a staff account through a public API. Verify the account email first, then assign `staff` or `admin` through a controlled database operation with direct database access. Do not store or commit database credentials in the repository.
