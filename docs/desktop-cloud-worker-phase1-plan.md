# Desktop Cloud Worker — Phase 1 Implementation Plan

Status: Source-inspection plan; no worker implementation is claimed
Date: 2026-11-16
Target branch: `feature/studio-ai-integrated-release-candidate`

## 1. Verified current contract

### Cloud task API

- `POST /api/v1/tasks/claim` accepts a device ID and atomically leases at most one queued task.
- The lease duration is 10 minutes (`WORKER_LEASE`).
- A device with an active lease or non-ready state cannot claim another task.
- Expired running tasks return to `queued`; expired cancellation requests become `cancelled`.
- `POST /tasks/{id}/complete` and `/fail` require the same account-owned device that claimed the task and an active lease.
- `POST /tasks/{id}/cancel` changes queued work to terminal `cancelled`, or running work to `cancel_requested`.
- `GET /tasks/{id}` exposes task state to its owning account.
- Task payloads are metadata-only. Local paths/media fields are rejected and results are capped at 64 KB.

### Device lease renewal

- Device heartbeat runs every 240 seconds in the GUI.
- The API heartbeat extends an active task lease by another 10 minutes and keeps the device busy.
- Device registration also renews an active lease.
- Therefore a Worker must keep heartbeat alive while executing, and heartbeat state must not accidentally mark an active task ready.

### Desktop connector and GUI

- `CloudConnector` already provides authenticated `claim_task`, `complete_task`, `fail_task`, `get_task`, `cancel_task`, and heartbeat methods.
- Cloud access token is stored through the Windows DPAPI-backed `CloudSessionStore`.
- Device ID is persisted locally and scoped to the signed-in account by the API.
- `gui.py` currently starts a heartbeat thread every four minutes. This is not a task worker.
- `gui_workers.py` currently contains local render/auto-pipeline thread wrappers only.
- No Cloud Worker polling, handler dispatch, cloud-task cancellation loop, or worker lifecycle is currently implemented.

## 2. Critical blocker: no safe task handlers

The API accepts these task types:

| Task type | Required device capability | Verified local handler |
|---|---|---|
| `creative_plan` | none | Not found |
| `media_analysis` | `media-analysis` | Not found as a Cloud task handler |
| `storyboard` | `render-planning` | Not found |
| `script` | none | Not found |
| `audio_analysis` | `audio-analysis` | Not found as a Cloud task handler |

Existing local analysis/creative modules are not automatically safe substitutes for these Cloud task contracts. Some require local media indexes or output paths, while Cloud task payloads explicitly prohibit sending those paths. No task handler may be inferred from a matching capability label.

No AI provider call is authorized by this phase. No API key, paid service, or media upload may be introduced.

## 3. Required API contract adjustment before polling

The current claim endpoint selects the oldest compatible queued task, but it does not accept a worker-supported task-type allowlist. A generic worker could therefore lease work it cannot execute.

Add an optional `supported_task_types` field to the claim request, validate it against the server's fixed task-type allowlist, and select only tasks in that set. Keep backward compatibility for existing clients by preserving the current behavior when the field is omitted. The Desktop Worker must always send a non-empty explicit allowlist and must never claim tasks outside its registered handler map.

This change needs API tests for:
- supported type is claimable;
- unsupported type remains queued;
- empty/unknown type list is rejected;
- old clients without the field retain current behavior;
- device capability requirements still apply;
- a device cannot hold two active leases.

## 4. Proposed additive implementation

### New files

1. `src/wedding_editor/cloud/worker.py`
   - Worker lifecycle with injected connector, device ID, handler registry, stop event and bounded polling interval.
   - Strict task envelope validation (ID, type, profile, prompt, options, status).
   - Claim only registered task types.
   - Dispatch only to explicitly injected handlers; no dynamic imports, eval, shell commands or arbitrary paths.
   - Complete with metadata-only results; fail with sanitized error text.
   - Poll cancellation state for the active task and pass a cancellation signal to cooperative handlers.
   - Use bounded exponential backoff for transient network errors.
   - Never log bearer tokens, prompts, local paths or media content.

2. `tests/test_cloud_worker.py`
   - Fake connector and deterministic handler tests.
   - Queued -> claimed -> completed / failed.
   - Cancellation before and during execution.
   - Unknown/malformed task rejected without dispatch.
   - Handler exception sanitized and reported.
   - Transient offline/network error backs off and retries.
   - Stop event exits promptly.
   - No media paths or file payloads reach connector results.

### Existing files to change only after the new module is reviewed

1. `cloud-api/app/api/tasks.py`
   - Add the explicit supported-task-type claim filter.
2. `cloud-api/tests/test_task_safety.py`
   - Add allowlist and backwards-compatibility coverage.
3. `src/wedding_editor/cloud/connector.py`
   - Extend `claim_task` to send the explicit allowlist.
4. `src/wedding_editor/gui.py`
   - Integrate Worker start/stop only after at least one real, approved handler exists.
   - Coordinate heartbeat state with active Cloud task state.
   - Stop worker cleanly on logout/window close.
5. `tests/test_cloud_connector.py`
   - Cover the extended claim payload.

## 5. Safety and lifecycle requirements

- Start disabled unless the user has an authenticated Cloud session and the device is registered.
- Do not start a polling thread merely because the GUI opens.
- No task handler may access original media unless a separately approved local workflow provides a validated source reference; Cloud payloads themselves must not contain local paths.
- No source media upload, copy, move, rename, delete, overwrite, or external provider call.
- Only fresh OUTPUT workspaces may receive generated artifacts; no output path is returned to Cloud.
- Device heartbeat must renew the active lease at an interval comfortably below 10 minutes. Existing four-minute heartbeat is suitable as a baseline, subject to tests.
- A lost network connection must not be treated as task completion. The lease may expire and the server may requeue the task; handlers must therefore be idempotent or limited to non-side-effecting work until idempotency is proven.
- Do not add a lease-renewal endpoint unless heartbeat proves insufficient.
- Do not execute arbitrary task-provided code, commands, URLs, paths, or plugin names.
- Keep PR #15 Draft and unmerged. Do not deploy.

## 6. Implementation order and acceptance gates

1. Add and test the API task-type allowlist. No desktop polling yet.
2. Add the connector's explicit allowlist payload and tests.
3. Implement the generic Worker state machine against fake connectors/handlers.
4. Define and approve real task handlers one by one. Until a handler is implemented and tested, its type must not be advertised by the Worker.
5. Integrate lifecycle into GUI only when at least one handler is safe and useful.
6. Run targeted desktop and Cloud API CI, then the complete relevant PR checks.

The Worker phase is not complete until tests prove safe claim filtering, one-task-per-device, lease renewal, cancellation, offline recovery, idempotent retries, and metadata-only results. A green unit-test suite does not substitute for Windows GUI, real Cloud deployment, or Premiere testing.

## 7. Current decision

**Do not start the Worker against the current API as-is.** First add claim-time task-type filtering, then implement a dormant/testable Worker framework. Real task execution remains disabled until explicit handlers are available. This prevents a newly added background service from claiming and failing customer tasks it cannot actually process.
