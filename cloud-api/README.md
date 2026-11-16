# Studio AI Cloud API

FastAPI service for account sessions, feature licensing, registered desktop devices and cloud task metadata.

## Local development

From this directory, create/activate a Python environment, install requirements, then run:

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8001

Health: http://127.0.0.1:8001/api/v1/health
Development API docs: http://127.0.0.1:8001/docs

## Device and task endpoints

- POST /api/v1/auth/desktop/login: issue a revocable 12-hour bearer session for the installed desktop app.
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

Apply `migrations/0004_support_conversations.sql` after the existing staff-role/audit migration before deploying this support API.

## Media protection

No endpoint accepts media bytes, local file paths, thumbnails or project files. Task options reject known media/path fields and local filesystem paths. Desktop media analysis and Premiere import remain local and require explicit user confirmation.

## Tests

    python -m unittest discover -s tests -v

## Production boundary

Development uses a local SQLite database. Production requires a configured DATABASE_URL, strong SESSION_SECRET_KEY, HTTPS, migrations, rate limiting, secure secret management and a reviewed deployment. The current task API stores metadata and lifecycle state only; it does not execute AI jobs yet.
