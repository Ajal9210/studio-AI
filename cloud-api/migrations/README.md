# Database migrations

Apply SQL migrations to the configured production database before deploying the matching API version. Back up the database first and record each applied migration. Migration 0002 adds the JSON metadata result column to cloud_tasks. The development SQLite startup path applies the equivalent additive change automatically. Production startup deliberately does not mutate schema.
