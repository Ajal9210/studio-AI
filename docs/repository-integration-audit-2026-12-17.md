# Two-repository integration audit

Date: 2026-12-17

## Repositories reviewed

- Primary: `Ajal9210/studio-AI`, branch `main`, reviewed head `43efa83da2c482187757e69e5a7cb72c1d05e98b`.
- Secondary: `Ajal9210/Studio-AI-tayyori`, branch `main`, reviewed head `d1a574802eb56a7f631ac3d113764d1628e8e1dd884d10be0ff69f3ee9e3cae3`.

## Decision

Use `studio-AI` as the canonical source tree. It contains the actual application package, analysis/core/render modules, Premiere CEP extension, backend licensing/update code, profile configuration, and unit tests.

Do not merge the secondary repository wholesale. Its tree is a release/installer snapshot rather than a second source implementation: it has no `src/wedding_editor/`, `tests/`, `backend/`, `premiere-extension/`, `configs/`, `cloud/`, or `web/` source trees. Its README and setup scripts refer to paths that are absent from that repository.

## Candidate transfer review

| Secondary item | Decision | Reason |
|---|---|---|
| `AGENTS.md`, `README.md`, `WORK_QUEUE.md` | Keep primary versions | Equivalent project rules/docs already exist in the canonical tree; primary docs are the source of truth. |
| `pyproject.toml` | Do not copy | Primary package metadata already targets the existing source tree and pins Python to 3.12. Secondary broadens Python support without corresponding compatibility evidence. |
| `SETUP_AND_RUN.ps1/.bat` | Do not copy as-is | References missing `installer/ensure_ffmpeg.ps1`, `tools/uv/uv.exe`, `installer/install_cep_panel.ps1`, and icon paths. It may also install Python system-wide, which is not acceptable as an unattended setup action. |
| `RUN_ALL_CHECKS.ps1` | Do not copy as-is | It references missing source/test paths and reports success even when important checks are skipped. |
| `docker-compose.yml` | Do not copy | References absent `cloud/` and `web/` build contexts and SQL initialization file. |
| `StudioAI.exe` | Do not import | Binary is not source code; it has not been statically or dynamically verified against the current source tree. |
| `.env.txt` | Reject and treat credentials as exposed | It contains secrets and payment-related data. Never copy it into the canonical repository. Rotate exposed credentials and remove the file from the secondary repository/history. |

## Existing canonical implementation

The primary repository already contains:
- protected path policy, SafeWriter, source SHA-256 manifest sessions;
- media inventory, scene analysis, audio synchronization and timeline/EDL/XML export;
- Premiere CEP panel and authenticated local bridge;
- render plan/executor/adapters;
- signed entitlement verification and updater foundations;
- orchestration contracts, module registry and job state machine;
- unit tests for these components.

The orchestration package is still a foundation, not a complete end-to-end AI Core executor. The phase-one design explicitly requires a sequential executor, progress/cancellation, structured results, checkpoints/recovery, and synthetic end-to-end validation. The existing `run_auto_pipeline` must remain the compatibility path until the new path is proven.

## Profile discrepancy

The canonical catalogue had seven legacy profile IDs on the reviewed main commit. This branch adds `motion_design` as the eighth profile without renaming or changing any legacy ID, and extends catalogue/template tests. The secondary README's claim that all eight profiles were already implemented was not evidence of implementation.

## Security action required

The secondary repository contains a tracked `.env.txt`. Treat all values in it as compromised. Rotate the database password, session/webhook secrets, Telegram bot token, and Ed25519 signing/update private key. Assess the exposed payment information with the relevant provider. Deleting the file alone does not revoke credentials or remove them from Git history.

## Scope and verification

Repository inspection itself was read-only. The only repository changes are additive commits on this integration branch. No source files were copied from the secondary repository; no media, Premiere projects, secrets, or release binaries were copied. No installer was run and no full test suite is claimed as passed.

The next implementation work belongs in the canonical repository: complete the Phase 1 orchestrator additively, preserve the existing pipeline, add synthetic tests for cancellation/required-vs-optional failures/checkpointing/source-integrity, then open a reviewable PR. Do not claim the phase complete until those tests and acceptance checks pass.
