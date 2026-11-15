# Studio AI Cloud Connector - Integration Plan
Date: 2026-11-15
Status: implementation plan, not a live integration

## 1. Objective
Connect the Studio AI website/account portal, the Studio AI desktop client, and the existing Premiere local bridge through one authenticated cloud account and a task handoff protocol.

The website is the account and control surface. The desktop application remains the local media worker. Premiere Pro remains the user's editing environment. The cloud coordinates identity, entitlements, AI requests, task state and deliverable metadata; it must not become a remote file browser for the user's computer.

## 2. Verified current baseline

### Abdulloh workspace
Repository: C:\Users\Abdulloh\Projects\vanta-ai-studio
- Next.js 16 / React 19 frontend.
- FastAPI backend under /api/v1.
- Existing account routes: register, verify-email, login, me, logout; seven-day HttpOnly SameSite=Strict session cookie.
- Argon2id password hashing; opaque session token digests stored server-side.
- Existing capability catalogue: ten eligible modules; base 3 slots, +3 per paid add-on, maximum 12.
- Existing capability selection endpoints.
- Google OAuth is scaffolded but disabled until credentials are configured.
- Development SQLite is local-only. Production migrations, email provider, payment provider, rate limits, production database and deployment are not complete.
- No media upload endpoint is present in the inspected API router registration.

### Main desktop workspace
Repository: D:\Projects\wedding-ai-editor on DESKTOP-LTHK13D
- Existing local-first media analysis and safe source reader/writer boundaries.
- Existing Ed25519 entitlement verification and local trial/subscription registry foundations.
- Existing local Premiere Bridge binds to 127.0.0.1 and requires a session bearer token.
- Premiere Bridge currently supports a validated FCP7 XML import handoff with explicit confirmation in the CEP panel.
- Bridge does not silently create, save, close or overwrite Premiere projects.
- The desktop account login, cloud task connector and production entitlement API integration are not complete.

### Existing dual-PC rule
The main PC remains canonical for desktop-core architecture and release decisions. Abdulloh owns isolated web/cloud connector work. No same-file parallel edits. Use task branches, review, tests and safe sync. GitHub contains source and documentation only, never customer media, project files, secrets or outputs.

## 3. Target topology

Browser (Studio AI website)
  -> HTTPS -> FastAPI account/control API
  -> HTTPS outbound polling from Desktop Connector
  -> Desktop local task runner
  -> validated local analysis / output-only writer
  -> local 127.0.0.1 Premiere Bridge
  -> Premiere CEP panel confirmation
  -> Premiere Pro

Important network rule: the desktop initiates outbound HTTPS connections to the cloud. Do not expose a port on the user's router or make the desktop publicly reachable. The cloud must never call into the user's PC.

## 4. Task lifecycle

1. User signs into the Studio AI website.
2. User signs into Studio AI Desktop using a device authorization flow. Do not copy a browser session cookie into the desktop process.
3. Desktop registers a device and receives a revocable, device-scoped credential stored with Windows DPAPI (or equivalent OS secure storage).
4. Website creates a task with a task type, selected profile, user prompt, capability requirement, consent record and safe options. The task contains no local file path.
5. Desktop polls for tasks using its device credential and receives only tasks authorized for that account, device and entitlement.
6. Desktop validates task schema, capability, expiry, idempotency and user consent before execution.
7. Any local media analysis runs locally against read-only sources. Derived outputs go to a new task-specific output folder with no-clobber writes.
8. Cloud AI may receive only the user prompt and explicitly consented, minimized, sanitized analysis facts. Never send source media, thumbnails, transcripts, file paths, Premiere project files or raw edit metadata by default. Any future media upload must be a separate opt-in feature with a separate privacy/security review.
9. Desktop returns task status and a sanitized result summary. A locally generated XML/EDL package remains local unless the user explicitly chooses to share it.
10. If the user requests Premiere handoff, desktop queues the validated local XML through the existing local Bridge. CEP displays the existing explicit confirmation. No cloud process can trigger Premiere import directly.
11. Task completion is acknowledged idempotently. Retries must not repeat file writes or Premiere imports.

## 5. API contract proposal
All routes are proposed targets, not currently implemented unless explicitly listed in the verified baseline above. Keep them under /api/v1.

Device authorization:
- POST /devices/authorization/start
- POST /devices/authorization/poll
- POST /devices/register
- POST /devices/heartbeat
- GET  /devices
- POST /devices/{device_id}/revoke

Task control:
- POST /tasks
- GET  /tasks/{task_id}
- POST /tasks/{task_id}/cancel
- POST /devices/{device_id}/tasks/claim
- POST /tasks/{task_id}/events
- POST /tasks/{task_id}/complete
- POST /tasks/{task_id}/fail

Task envelope minimum:
- task_id: UUID
- schema_version: integer
- account_id and device_id: server-derived, never trusted from request body
- task_type: allowlisted enum
- profile_id: allowlisted stable identifier
- capability_ids: stable IDs checked against server entitlements
- prompt: bounded plain text
- options: strict typed allowlist, no arbitrary commands or paths
- consent: explicit per-task flags and timestamp
- created_at, expires_at
- idempotency_key
- status and progress: server-controlled lifecycle

Never accept shell commands, Python snippets, arbitrary URLs, local paths, arbitrary filesystem destinations, executable scripts or unvalidated XML in a cloud task.

Task states:
queued -> claimed -> running -> awaiting_user (optional) -> completed
                                  -> failed
                                  -> cancelled
Expired tasks cannot be claimed. A task claim has a short lease and heartbeat; lease expiry permits safe re-claim only when the operation is idempotent. Completion/failure is accepted once for the active lease.

## 6. Device pairing
Recommended initial UX:
- Website shows a short-lived one-time pairing code.
- Desktop displays a device code and polls the authorization endpoint.
- User confirms the matching device in the signed-in website session.
- API issues a device-scoped refresh credential, not a reusable website session.
- Store credential using Windows DPAPI. Support revoke from account portal.
- Pairing code expires quickly, is single-use, rate-limited and stored hashed.
- Never display or log the long-lived device credential.

## 7. Security and privacy requirements
- HTTPS only in staging/production.
- Desktop makes outbound requests only; no inbound public listener.
- Separate browser sessions, device credentials and local Premiere Bridge token.
- Short-lived access tokens; rotate/revoke device credentials.
- Device/account/entitlement authorization on every claim and task mutation.
- Strict Pydantic schemas, request size limits, rate limits, CSRF protection for cookie-authenticated browser mutations, audit events and idempotency.
- Task allowlist and schema versioning. Reject unknown task types and unknown fields where appropriate.
- Do not put secrets in the Next.js public environment or Git.
- Never log prompts containing personal information, credentials, media content or local paths.
- No media upload route in the account/licensing API.
- Cloud task payloads must not contain absolute or relative filesystem paths.
- Local task runner uses existing SourceReader and SafeWriter boundaries; source and output roots must not overlap.
- Originals are never deleted, moved, renamed, overwritten or modified.
- Premiere handoff remains local, bounded, authenticated and user-confirmed.
- Revoke a device immediately for future cloud task claims. Local existing projects and outputs remain accessible.

## 8. Implementation stages and ownership

C0 - Contract and baseline (this document)
- Owner: architecture / main PC review.
- Record exact current routes, credential boundaries, task schema, threat model and source-protection invariants.

C1 - Backend device pairing and registry
- Owner: Abdulloh.
- Additive FastAPI modules only; no changes to desktop core.
- Synthetic accounts/devices only. Add migrations before production use.
- Tests: expiry, single-use pairing, wrong account, revoked device, rate limit, replay, credential rotation.

C2 - Desktop Cloud Connector client
- Owner: main PC desktop integration, after C1 contract review.
- Separate module; outbound HTTPS polling, secure credential store, bounded retry/backoff, task schema validation.
- Do not alter media core or Premiere Bridge contract.
- Synthetic tasks only.

C3 - Website device and task UI
- Owner: Abdulloh.
- Device pairing, device list/revoke, task creation/status/cancel, Uzbek/Russian/English.
- Do not imply cloud media editing is active until an actual provider and task worker are configured.

C4 - Local task execution
- Owner: main PC.
- Connect only allowlisted task types to existing local analysis plans.
- Use synthetic media fixtures first.
- Every output task-scoped and no-clobber.

C5 - AI provider adapter
- Separate provider interface and explicit consent policy.
- Start with text prompt + sanitized metadata only.
- Provider selection, data region, retention and billing require owner approval before production.

C6 - Premiere handoff
- Reuse existing local Bridge. Do not create a second bridge.
- XML generated locally, path constrained to output root, CEP confirmation remains mandatory.
- Real Premiere test only with a separate test project and explicit approval.

C7 - Staging and security gate
- PostgreSQL migrations, HTTPS, secrets management, monitoring, backup/restore, rate limits, privacy/terms, threat review.
- No public launch before explicit owner approval.

## 9. Acceptance tests
- A website account can pair only a device after explicit confirmation.
- One-time code cannot be reused or used after expiry.
- Device A cannot claim Device B's tasks.
- Revoked device cannot claim new tasks.
- Task cannot request an unlicensed capability.
- Task cannot contain a local path, arbitrary command, script or arbitrary destination.
- Repeated claim/complete requests do not duplicate work.
- Cloud outage does not corrupt or block existing local projects.
- No original media is uploaded by any connector path.
- Local analysis reads source files read-only and writes only into a separate output directory.
- Premiere import never occurs without CEP user confirmation.
- Synthetic tests pass on both workstations; no real media or active Premiere session is touched.

## 10. Explicit non-goals for first release
- Cloud rendering or cloud storage of customer media.
- Remote desktop/control of the user's PC.
- Direct cloud-to-Premiere commands.
- Automatic import, project save, project replacement or render submission.
- Automatic updater installation.
- Production payment processing before provider selection and webhook review.
- Public deployment before domain, hosting, data region and legal/privacy decisions are approved.

## 11. Next action
The metadata-only desktop sign-in, Windows DPAPI token storage, per-installation device ID,
device registration and periodic heartbeat are implemented on the integration branch.
The next implementation phase is a separately tested cloud task worker and result handoff.
Do not enable automatic Premiere import or any media upload as part of that phase.


## Desktop Cloud sign-in and device presence

The desktop app now includes a **Studio AI Cloud** sign-in dialog. It accepts the
Cloud API origin (HTTPS; plain HTTP is allowed only for localhost), account email,
and password. The password is used for the login request only and is not written
to local settings. The 12-hour bearer session is encrypted with Windows DPAPI for
the current Windows user and stored under `%LOCALAPPDATA%\StudioAI\`. The API
origin and a generated per-installation device ID are stored separately as
non-secret settings.

After sign-in, the desktop registers its device and sends a heartbeat. While the
app is open, heartbeats are refreshed every four minutes. The connector transmits
device metadata only. It does not scan media folders, upload photos/videos, or
send local paths. The account session can be revoked from the dialog's **Chiqish**
action.

**Still not implemented:** cloud task execution/worker, automatic task polling,
AI job result delivery, production deployment, production database migrations,
rate limiting, and live two-computer account verification. The task API currently
stores task metadata only. Premiere import remains behind the existing user
confirmation step.

## Task dispatch protocol (phase 2)

The Cloud API now supports an authenticated, device-scoped task lifecycle:

1. A registered device claims the oldest queued task assigned to that device. Claim is an atomic status transition from queued to running.
2. The device posts a JSON-only result to the completion endpoint, or a bounded error to the failure endpoint.
3. A cancellation received while running becomes cancel_requested; the device's next completion/failure acknowledgement closes it as cancelled.
4. Results are limited to 64 KB and reject local paths, media bytes, filenames, and known file-path fields. The desktop connector performs the same checks before sending.
5. A device cannot claim or complete another device's task, and account ownership is enforced by the bearer session.

This is the dispatch protocol, not an AI execution engine. No task handler or model provider is configured in this repository yet. Media-analysis tasks must not be claimed by an unattended worker until a local user selects/approves the media and the protected local analysis pipeline is connected. The next stage is provider configuration and task-type-specific handlers with explicit media approval; do not invent results or auto-import into Premiere.

Production database deployment must apply cloud-api/migrations/0002_cloud_task_result.sql after taking a backup. Development SQLite startup performs an additive migration automatically.
