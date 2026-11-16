# Studio AI closed beta deployment

## Goal

Prepare a small, invitation-only web test for trusted acquaintances. The public website may be opened by URL, but creating a new account in production requires the private beta invite code. Do not publish that code with the website URL.

## Hosting layout

- Render Free Web Service: Next.js website and Admin UI.
- Render Free Web Service: FastAPI Cloud API.
- Supabase Free: PostgreSQL database.
- Both Render services are configured in Singapore.
- The web service proxies `/api/v1/*` to the API using `STUDIO_API_INTERNAL_URL`.

The API origin is intentionally configured as a public HTTPS URL for the initial Free-tier setup. Render documents that Free web services can send private-network requests but cannot receive them, so do not assume the API can be reached through Render's private network on the Free plan: https://render.com/docs/private-network

## Render Blueprint

The root `render.yaml` defines both services with `autoDeploy: false`. Import this repository into Render as a Blueprint only after reviewing this file. The Blueprint is configuration, not a deployment confirmation.

During initial Blueprint setup, provide:

- `DATABASE_URL`: Supabase PostgreSQL connection string, using SQLAlchemy's `postgresql+psycopg://` driver prefix and SSL required.
- `BETA_INVITE_CODE`: a randomly generated secret with at least 24 characters. Share it privately with invited testers, separately from the website URL. In production, a valid invite code authorizes account creation and email verification is intentionally not required because no email delivery provider is configured yet.
- `FRONTEND_BASE_URL`: the actual HTTPS URL assigned to the Render web service.
- `CORS_ORIGINS`: a JSON array containing the actual HTTPS website origin, for example `["https://your-web-service.onrender.com"]`.
- `STUDIO_API_INTERNAL_URL`: despite the legacy variable name, enter the API's actual public HTTPS origin, for example `https://your-api-service.onrender.com`.

Render generates `SESSION_SECRET_KEY` automatically. Do not commit real secrets or invite codes to Git.

## Supabase setup

1. Create a Free Supabase project in a nearby supported region.
2. Copy its PostgreSQL connection string from Project Settings -> Database.
3. Prefer the Session Pooler connection for a hosted app when a direct connection is not reachable from the host.
4. Change the URL scheme to `postgresql+psycopg://` and ensure SSL is required.
5. For a brand-new empty database, apply the SQL files in `cloud-api/migrations/` exactly in this order: `0001_initial_schema.sql`, `0002_cloud_task_result.sql`, `002_worker_task_leases.sql`, `0003_staff_roles_and_audit.sql`, then `0004_support_conversations.sql`.
6. Do not run `0001_initial_schema.sql` on an existing database. Back up and inspect an existing database, then apply only migrations not already applied, in the dependency order documented in `cloud-api/migrations/README.md`.
7. Keep database credentials only in Render's secret environment variable store.

Production startup deliberately does not create or mutate the database schema. All required migrations must be applied before the API is deployed.

## First test flow

1. Open the website URL and check the landing page.
2. Share the website URL and invite code privately with a small trusted group.
3. Each tester creates an account with their own email and the invite code.
4. Ask testers to report login issues, layout problems, confusing labels, and workflow blockers.
5. Keep AI provider calls, payments, and original-media uploads disabled during this initial test.
6. Review feedback before expanding the tester group.

## Free-tier limitations

Render Free web services can spin down after inactivity and may take around a minute to wake. Supabase Free projects can pause after inactivity and have limited database storage, egress, and backup capabilities. This setup is for a limited test, not production launch. Re-check current provider limits before relying on the environment.

## Deployment gate

Do not import the Blueprint, create provider resources, or deploy until the project owner has reviewed the final configuration and explicitly approved deployment. The current repository branch and PR are preparation only.
