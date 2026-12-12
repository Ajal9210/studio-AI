# Studio AI Cloud API

FastAPI service for account sessions, feature licensing, registered desktop devices and cloud task metadata.

## Local development

From this directory, create/activate a Python environment, install requirements, then run:

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8001

Liveness: http://127.0.0.1:8001/api/v1/health
Readiness (includes `SELECT 1` against the configured database): http://127.0.0.1:8001/api/v1/ready
Development API docs: http://127.0.0.1:8001/docs

## Device and task endpoints

- POST /api/v1/auth/desktop/login: issue a revocable 12-hour bearer session for the installed desktop app.
- POST /api/v1/auth/google/login: start Google OAuth; pass `invite_code` only for a new closed-beta account. The API validates it and stores a signed one-use authorization flag in the signed session cookie, never in the OAuth URL.
- GET /api/v1/auth/google/login: sign in to an existing Google account. A new production account is rejected at callback unless the POST invite flow was used.
- POST /api/v1/devices/register: register a device and approved capability identifiers.
- POST /api/v1/devices/heartbeat: update the device state.
- GET /api/v1/devices: list devices owned by the signed-in account.
- POST /api/v1/tasks: create a cloud task containing prompt/profile/options metadata only.
- GET /api/v1/tasks: list the current account's tasks.
- GET /api/v1/tasks/{task_id}: read a task owned by the current account.
- POST /api/v1/tasks/{task_id}/cancel: request task cancellation.

## Staff Admin and customer support

- GET /api/v1/admin/overview, /users, /devices, /tasks, /subscriptions and /audit: verified staff/admin inventory and audit views.
- POST /api/v1/support/conversations and GET /api/v1/support/conversations: customer support requests and owner-scoped inbox.
- GET /api/v1/support/conversations/{id}/messages and POST to the same path: conversation history and replies.
- PATCH /api/v1/support/conversations/{id}/status: verified staff/admin triage.

### Database migrations

For a brand-new empty PostgreSQL database, apply these files in this exact order:

1. `0001_initial_schema.sql`
2. `0002_cloud_task_result.sql`
3. `002_worker_task_leases.sql`
4. `0003_staff_roles_and_audit.sql`
5. `0004_support_conversations.sql`

Do not rely on lexical filename sorting: `002_worker_task_leases.sql` belongs after `0002_cloud_task_result.sql`. For an existing database, do not run `0001_initial_schema.sql`; inspect the schema, take a backup and apply only migrations that are confirmed missing. Migrations are not applied automatically at production startup.

## Media protection

No endpoint accepts media bytes, local file paths, thumbnails or project files. Task options reject known media/path fields and local filesystem paths. Desktop media analysis and Premiere import remain local and require explicit user confirmation.

## Tests

    python -m unittest discover -s tests -v

## Production boundary

Development uses a local SQLite database. Production requires a configured PostgreSQL DATABASE_URL (the service normalizes Render postgres:// URLs to the installed psycopg 3 driver), strong SESSION_SECRET_KEY, a private BETA_INVITE_CODE, HTTPS, migrations, rate limiting, secure secret management and a reviewed deployment. The /api/v1/ready endpoint verifies database connectivity; Render should use it as the API health check. Set the web service STUDIO_API_BASE_URL to the API service public HTTPS origin without a trailing slash. Set CORS_ORIGINS as a JSON array, for example `[\"https://your-web-host.example\"]`. Set FRONTEND_BASE_URL to that same web origin. Google sign-in is optional: set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and the exact HTTPS GOOGLE_REDIRECT_URI together; leave both client credentials unset to disable it. The current task API stores metadata and lifecycle state only; it does not execute AI jobs yet.
