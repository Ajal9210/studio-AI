# Studio AI Cloud Connector API Contract (v1)

Status: implementation contract for the first integration slice. This is not a
claim that a production cloud service is deployed.

## Responsibilities

- Web account and licensing remain authoritative in the cloud API.
- Desktop authenticates with a short-lived/revocable bearer session issued by
the account service. Do not store a password in the desktop connector.
- Desktop sends device identity, app version, capability labels, heartbeat,
task state and task result metadata only.
- Original photos, videos, audio, project files, local paths, thumbnails and
raw media are never uploaded by this connector.
- Media analysis and Premiere handoff remain local unless a future feature is
separately designed, permissioned and reviewed.

## Endpoints

All endpoints are under /api/v1 and require an Authorization bearer session.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /devices/register | Register a device ID and non-sensitive capability labels |
| POST | /devices/heartbeat | Update app version and ready/busy/offline state |
| GET | /tasks?limit=20 | List the signed-in user's cloud task metadata |
| GET | /tasks/{task_id} | Read one task and its status |
| POST | /tasks/{task_id}/cancel | Request cancellation of a queued/running task |

## Data rules

The device_id is an application-generated random identifier, not a Windows
user name, serial number, MAC address or filesystem path. Capabilities are an
allowlisted set of feature identifiers. Task payloads may contain prompt text,
creative profile, task type and user-selected options. They must not contain
absolute paths, filenames, media bytes, EXIF metadata or project documents.

### Metadata privacy rules (Desktop + Cloud API)

The Desktop connector and Cloud API independently enforce the same rules.
Update both validators and their regression tests together.

1. Normalize metadata keys before matching. CamelCase/PascalCase and
   punctuation are converted to snake_case (filePath becomes file_path).
   Reject known file/media fields and keys ending in _path, _file,
   _filename, _uri, _directory, _folder or _bytes. Safe keys such as
   file_size and source_media_policy remain allowed.
2. Reject string values containing file: URIs, UNC shares, Windows drive
   paths, POSIX home/system paths, relative paths (./, ../, ~/), and
   known media/project filename extensions such as .mp4, .mov, .mxf,
   .wav, .prproj, .aep and .jpg.
3. Continue allowing normal web URLs and ordinary creative prose. These
   checks are designed to block local filesystem references, not general text.

## Security requirements

- HTTPS is mandatory outside loopback development.
- Verify the bearer session on every request and scope every resource to its
authenticated user.
- Enforce device ownership, per-user task ownership and request-size limits.
- Apply persistent PostgreSQL/SQLite-backed per-account rate limits:
  device registration (30/minute), heartbeat (240/minute), task creation
  (60/minute), registration (5/15 minutes), email verification (10/15 minutes),
  and browser/Desktop login (10/15 minutes). Limited responses return HTTP 429
  with Retry-After; browser clients may read that header through CORS.
- Store token digests, never raw long-lived tokens.
- Log event IDs and status transitions, not prompts or local file paths.
- Cancellation is a request; local workers stop only at safe checkpoints.
- Never auto-import into Premiere. Existing visible confirmation remains.

## Desktop client implementation

The Python package at src/wedding_editor/cloud/connector.py is the first local
client slice. It supports device registration, heartbeat, task listing/detail
and cancellation. It has no media upload method by design. Cloud task execution
and the web-side API routes are the next integration slice.

## Rollout

1. Keep the integration on feature/cloud-web-desktop-integration.
2. Add API routes using the existing account/session database, with tests for
   user and device isolation.
3. Add the web account's device/task views against the same API contract.
4. Connect desktop login to a revocable bearer session without persisting
   passwords or long-lived secrets in plaintext.
5. Run unit, security and two-device integration tests before a pull request.
