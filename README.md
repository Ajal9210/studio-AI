# Studio AI

KARIMOV PRODUCTION

Studio AI is a universal, local-first AI video-production assistant designed to
prepare and coordinate creative workflows with Adobe Premiere Pro.

It is not limited to weddings. Project profiles include weddings, events,
commercials, product videos, social media, automotive and custom work.

## Safety principles

- Original photos, videos and audio are read-only.
- Source media is never renamed, moved, overwritten or deleted.
- Generated project data and media-analysis outputs go only to the configured
  output root.
- Premiere XML import requires a visible human confirmation in the CEP panel.
- The local Premiere bridge binds only to 127.0.0.1 and requires a session token.
- License and update services exchange metadata and signed manifests only.
  User media and project files are not uploaded.
- Automated tests use synthetic files and temporary folders.

## Current implemented foundation

- Protected project creation and project browsing.
- Eight validated creative profiles, including Motion Design, with project-specific sequence defaults.
- Media indexing, scene detection, audio analysis and quality scoring foundations.
- EDL and FCP7 XML generation for Premiere import.
- Authenticated loopback Premiere bridge with bounded command/result queues.
- Ed25519 entitlement verification and server-side five-day trial registry.
- Unique account-bound paid activation keys, configurable device seats, device deactivation and subscription revocation.
- Profile-selected analysis plans; social/product profiles can skip camera-audio synchronization when it is not required.
- Signed update-manifest verification and hash-checked package staging.

## Important implementation boundaries

The current media-quality scoring is heuristic. The application does not yet
perform full semantic AI editing, automatic camera alignment, complete
beat-aware cutting, professional color grading, or automatic transition
rendering. The current Premiere bridge queues an XML import and waits for
explicit confirmation; it does not control every Premiere editing operation.

The CEP panel source has not yet been installed or practically tested inside
Premiere on this computer. All current integration checks are virtual.

The licensing code is a server-side foundation, not a deployed subscription
service. A SQLite registry now creates unique account-bound activation keys,
tracks configurable device seats and supports device deactivation and
subscription revocation. Account login, public API hosting, admin UI,
payment-provider webhooks and production HTTPS deployment are still missing.
Offline work is allowed through signed expiry plus a three-day offline-only
grace for monthly/yearly paid plans. The five-day trial has no grace extension;
server-confirmed online expiry blocks new jobs and exports immediately. Offline
revocation is learned at the next sync. The private signing key stays server-side.

The updater verifies signed manifests and stages verified packages. It does
not install or execute updates. The installation and rollback workflow will
be added only after the application distribution format is approved.

## Development

Requirements: Windows 10/11, Python 3.12, FFmpeg/FFprobe pinned by the project.

Run the desktop UI:
    python -c "from wedding_editor.gui import launch_gui; launch_gui()"

Run the full virtual test suite:
    python -m pytest -q

Run static checks:
    ruff check src tests backend
    mypy --strict src/wedding_editor/licensing backend/licensing src/wedding_editor/updater backend/updates

## Project layout

- src/wedding_editor/: desktop application and local workflow engine.
- src/wedding_editor/licensing/: public-key entitlement verification.
- src/wedding_editor/updater/: signed update verification and safe staging.
- backend/licensing/: server-only entitlement signing and trial registry.
- backend/updates/: server-only update manifest signing.
- premiere-extension/: Premiere Pro CEP panel source.
- configs/creative_profiles.yaml: editable creative profiles.
- tests/: virtual unit and integration tests.
- docs/: architecture and security contracts.


## Studio AI monorepo integration

The integration branch keeps the desktop application, web experience and cloud API in one repository while preserving separate application boundaries:

- web/: Next.js website, account and Studio workspace.
- cloud-api/: FastAPI account, licensing, device registration and cloud task API.
- src/wedding_editor/: local-first desktop application and workflow engine.
- src/wedding_editor/cloud/: metadata-only desktop connector client.
- premiere-extension/: Premiere Pro bridge panel.

Run the website from web/ with npm ci and npm run dev. Run the cloud API from cloud-api/ with its Python environment and uvicorn app.main:app --reload --host 127.0.0.1 --port 8000. The API's development database is local and must not be committed.

The cloud integration currently exchanges account, device and task metadata only. Original media and project files remain local. Production deployment, database migrations, desktop secure token storage and worker execution are not yet enabled.
