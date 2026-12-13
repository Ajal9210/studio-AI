# Studio AI Release 1.0 Completion Plan

Status: Active implementation plan
Date: 2026-12-13
Base branch: `beta/windows-desktop-distribution`
Base commit: `43efa83da2c482187757e69e5a7cb72c1d05e98b`
Working branch: `work/studio-ai-release-1.0-completion`

## 1. Purpose

Complete the existing Studio AI codebase as an additive, backward-compatible product release. This plan does not authorize a rewrite, destructive migration, production deployment, public release, or changes to customer media.

The working branch was created from the recorded base commit. All implementation and tests for this effort must stay on this branch until reviewed.

## 2. Product acceptance definition

Release 1.0 is acceptable only when all of the following are demonstrated on a clean supported Windows environment:

1. A signed/verified Windows installer installs and launches the desktop app without requiring the user to manually assemble Python dependencies.
2. The desktop app diagnoses its environment, detects supported Premiere Pro installations, and reports actionable errors.
3. The Premiere Bridge connects reliably and communicates using an authenticated, device/license-bound mechanism.
4. Media is inspected locally. Source media and existing Premiere projects are not moved, renamed, overwritten, or deleted.
5. The two-camera wedding workflow synchronizes media using reliable evidence (audio/timecode where available), reports uncertainty, and does not silently claim a sync when confidence is insufficient.
6. Studio AI creates an editable Premiere timeline/project output in a separate output location. Existing user edits and source projects remain untouched.
7. The user can review and modify the timeline in Premiere. Premiere Pro / Adobe Media Encoder remains the user's final export/render path; no central render server is a Release 1.0 dependency.
8. AI profile behavior is explicit, testable, and versioned. A profile must not be marked complete merely because it appears in a configuration file.
9. Licensing, subscription entitlements, and AI usage controls are enforced by the desktop app and trusted service boundaries.
10. Website, customer portal, administrator operations, updater, documentation, and support flows pass their respective security and integration tests before public launch.

## 3. Non-negotiable safety and compatibility rules

- Preserve the existing application architecture and working modules. Prefer small additive changes and adapters.
- Do not rewrite or remove existing files unless a reviewed change specifically requires it.
- Do not alter the base branch as part of this work.
- Do not touch real customer media or real Premiere projects during synthetic tests.
- Never overwrite an existing output. Use unique run/output directories and safe no-clobber writes.
- Keep source media, project files, media paths, thumbnails, transcripts, and edit decisions local. Licensing/account services receive only the minimum account, device, app-version, and entitlement metadata needed.
- Do not place secrets, private signing keys, activation keys, real customer paths, or credentials in source control or logs.
- Do not publish endpoints, deploy production infrastructure, configure real payments, or enable unattended auto-install/update until the owner approves the relevant release gate.
- Treat test evidence as dated and environment-specific. Historical test totals are not proof of current HEAD health.
- Report all user-facing diagnostics in Uzbek, with UI language support for Uzbek, Russian, and English.

## 4. Current evidence and known gaps

The audit to date inspected repository files on `beta/windows-desktop-distribution` at base commit `43efa83da2c482187757e69e5a7cb72c1d05e98b`.

Correction from follow-up path verification: the proposed `src/wedding_editor/orchestration/` package described in `docs/ai-core-phase1-design.md` is not present at the inspected branch/commit. Attempts to fetch `orchestration/runner.py` and `orchestration/desktop_pipeline.py` returned 404. Do not treat the orchestration contracts/runner/registry as implemented. Phase 1 design explicitly describes this package as proposed and implementation pending review. The actual existing integration is `gui.py` -> `gui_workers.run_auto_worker` -> `automation.run_auto_pipeline`.

Existing code/documentation includes:
- Python desktop application and orchestration contracts.
- A legacy one-command local pipeline in `src/wedding_editor/automation.py`, invoked from the Tkinter GUI through `gui_workers.py`.
- Creative profile configuration.
- Premiere extension/Bridge code and integration documentation.
- Licensing and update-signing primitives.
- Next.js web workspace and FastAPI cloud API workspace.
- Safe I/O, runtime guard, audit-log, and signed update-staging components.

Gaps requiring code-level verification or implementation:
- Add the proposed orchestration package only after inspecting the actual legacy pipeline and preserving its compatibility path. The GUI currently invokes `run_auto_pipeline` through a worker queue; verify cancellation, progress, failure, and recovery, which are not yet demonstrated as complete.
- Verify multi-camera synchronization behavior. The existing roadmap identifies alignment as not yet enabled; implement only after tests define the sync confidence contract.
- Run synthetic Premiere Bridge and XML import/open tests against the supported Premiere version. Repository presence is not proof of a working live connection.
- Wire license verification into all relevant desktop entry points, establish a stable device ID, protect local secrets with Windows DPAPI, and implement server refresh/revocation behavior.
- Complete account registration/login, email verification, password recovery, authenticated licensing API, payment-provider webhook verification, staff MFA/RBAC, and admin UI.
- Extend signed entitlement claims to include versioned capability selections and add-on slots.
- Complete updater installation/rollback, code-signing/Authenticode policy, key rotation, and update UI. Current signed verification and staging are not equivalent to a complete updater.
- Build and validate the Windows installer and clean-machine installation path.
- Define and implement Creative Memory only under an explicit privacy, user-control, and local-first contract.
- Verify each of the eight profiles through end-to-end acceptance tests; configuration presence alone is insufficient.

A historical synthetic GUI test report dated 2026-11-14 records 876 passing tests. Re-run the relevant suite against the working branch and record the exact command, environment, commit SHA, and result before using it as current evidence.

## 5. Priority work packages

### P0-A: Reproducible baseline and test inventory
- Record the working branch HEAD and repository status.
- Identify supported Python, Node, Windows, Premiere, and Media Encoder versions from existing project contracts.
- Run the existing unit and synthetic test suites without real media.
- Separate failures into pre-existing, environment-related, and introduced.
- Produce a machine-readable test summary and a human-readable Uzbek report.

Exit gate: baseline is reproducible and no destructive test touches user data.

### P0-B: Desktop orchestration end-to-end
- Trace UI action -> job request -> pipeline plan -> orchestrator runner -> module registry -> progress/result -> UI.
- Add missing adapters rather than replacing stable modules.
- Verify cancellation, retries, idempotency, progress events, exception handling, and safe output paths.
- Add synthetic integration tests for success and failure paths.

Exit gate: a synthetic job completes from the desktop entry point and returns a truthful result with logs and output artifacts.

### P0-C: Two-camera synchronization and Premiere handoff
- Define media probe and synchronization evidence contracts.
- Prefer timecode when valid; otherwise evaluate audio correlation and other supported evidence.
- Report confidence and offsets; require review when confidence is low.
- Generate an editable sequence/project in a new output folder.
- Validate XML structure, media references, frame-rate/timebase, audio alignment, duration, and Premiere import/open behavior.
- Keep final export under user control in Premiere/Media Encoder.

Exit gate: synthetic two-camera fixtures pass deterministic checks; a real wedding test is conducted only with separate explicit approval and non-destructive output settings.

### P0-D: Windows packaging
- Inventory runtime dependencies and bundled tools.
- Pin versions and verify hashes/signatures for downloaded components.
- Build installer in CI or an isolated build environment.
- Add install/repair/uninstall behavior and clear permission prompts.
- Test on a clean Windows account/VM with and without Premiere installed.
- Do not silently elevate privileges or install unrelated software.

Exit gate: repeatable installer build and clean-machine smoke test with recorded hashes.

### P1-A: License and entitlement integration
- Connect existing verifier and registry primitives to desktop startup and job gates.
- Add device identity and DPAPI-protected local credential storage.
- Define online refresh, revocation, offline grace, expiry, and recovery behavior.
- Version the signed claims contract for capability selections and add-on slots.
- Preserve access to users' existing projects and exports after expiry.

Business assumptions to validate against the owner's latest approved plan:
- 3-day trial.
- Annual plan concept at USD 19.
- Three selected base capabilities; add-ons provide additional three-capability slots.
- AI usage budgets with an 80% warning, approval-based overage, and carry-over rules only where explicitly configured.

Exit gate: synthetic account/device/license lifecycle tests pass; no production payment integration is enabled without approval.

### P1-B: Web ecosystem and administration
- Complete account lifecycle and session security.
- Implement PostgreSQL migrations and repository interfaces; retain SQLite only for local/test primitives where appropriate.
- Implement authenticated licensing endpoints and signed entitlement responses.
- Add payment webhook signature verification, idempotency, and replay protection.
- Add staff MFA, RBAC, immutable audit events, and admin workflows.
- Keep media and local project paths out of the web/licensing service.

Exit gate: staging-only end-to-end tests pass with synthetic accounts and test payment events.

### P1-C: Creative Memory and profile intelligence
- Define the memory schema, scope, retention, and user review/edit/delete controls before implementation.
- Store only useful creative preferences and explicitly approved project/profile rules; never store source media or private project content by default.
- Separate global user preferences from per-project decisions.
- Make memory retrieval explainable and allow users to override it.
- Version each creative profile and test profile-specific outcomes.

Exit gate: privacy review and synthetic preference/retrieval tests pass.

### P1-D: Updater and release engineering
- Complete verified package installation, rollback, and recovery.
- Add Authenticode signing policy and signing-key rotation.
- Provide stable/beta channels and release notes.
- Require user approval before installing an update until a separate safe unattended-update policy is approved.

Exit gate: tampered package, wrong hash, invalid signature, interrupted update, and rollback tests pass.

### P2: Product polish and release readiness
- Uzbek/Russian/English localization.
- Accessible diagnostics and user guide.
- Performance profiling on the documented minimum hardware.
- Crash reporting with privacy-safe metadata.
- Website product pages, pricing, downloads, status, and support.
- Final pitch deck, demo recording, technical dossier, and release notes.

Exit gate: all release checklist items are evidenced and signed off.

## 6. Required test layers

1. Static checks: formatting, lint, type checks, dependency/security scans.
2. Unit tests: contracts, parsers, sync math, entitlement decisions, safe I/O.
3. Integration tests: desktop pipeline, registry, local API, Premiere bridge adapters.
4. Synthetic end-to-end tests: two-camera media fixtures, generated project/timeline, installer.
5. Clean-machine tests: supported Windows and Premiere combinations.
6. Security tests: path traversal, unsafe media protocols, secret leakage, license replay, webhook replay, tampered updater packages.
7. Regression tests: existing projects remain readable and source files remain unchanged.

Every test report must record commit SHA, command, environment, pass/fail/skip counts, and artifact locations.

## 7. Branch and review policy

- Working branch: `work/studio-ai-release-1.0-completion`.
- Base branch: `beta/windows-desktop-distribution`.
- Keep commits small and scoped by work package.
- Do not merge to the base branch without review and explicit approval.
- Do not create a public release or deploy production services as part of ordinary implementation.
- Any schema migration must be additive, reversible where practical, and tested on synthetic data.
- Before changing an existing file, inspect its current content and tests; preserve existing behavior unless a documented acceptance requirement demands a change.

## 8. Release 1.0 sign-off checklist

- [ ] Baseline test suite rerun on this branch.
- [ ] Desktop orchestration end-to-end verified.
- [ ] Two-camera synchronization passes synthetic acceptance tests.
- [ ] Premiere Bridge and editable timeline handoff verified on supported Premiere.
- [ ] Installer passes clean-machine tests.
- [ ] License/device/entitlement flow integrated and tested.
- [ ] Website and customer portal pass staging tests.
- [ ] Admin security and payment webhook controls reviewed.
- [ ] Creative Memory privacy and user-control tests pass.
- [ ] Updater installation and rollback tests pass.
- [ ] No source media or existing project was modified during tests.
- [ ] Uzbek user guide, release notes, and support diagnostics completed.
- [ ] Owner approves release candidate and merge.

## 9. Immediate next action

Start with P0-A and P0-B: inspect the current source and test files, reproduce the baseline in a safe environment, then implement the smallest missing desktop orchestration adapters and tests. Do not jump to real wedding footage or production services before the synthetic gates pass.


## 10. Work log — 2026-12-13

- Created `work/studio-ai-release-1.0-completion` from base commit `43efa83da2c482187757e69e5a7cb72c1d05e98b`.
- Added this Release 1.0 completion plan.
- Added `.github/workflows/studio-ai-validation.yml` for Python 3.12, Ruff, mypy, and pytest validation.
- Added explicit `sync_application_status`, `timeline_mode`, and `multicam_timeline_ready` fields to the auto-run report. This makes it clear that current audio offset estimates are analysis-only and are not yet applied to the single-track rough-cut timeline.
- Updated the GUI status line to state that the sync estimate has not been applied to the timeline.
- Added regression assertions for these report fields.
- Follow-up source inspection confirmed the proposed orchestration package is not present in the inspected base branch; the real GUI path is `gui.py` -> `gui_workers.run_auto_worker` -> `automation.run_auto_pipeline`.
- GitHub Actions workflow run `49150158878` was created and ended in failure before a runner was assigned (`runner_id: 0`, no execution steps, no job logs available). This is an infrastructure/runner-start failure, not evidence that lint or tests failed or passed. Re-run CI when a GitHub-hosted runner is available.

Current branch HEAD at log entry: `6592cce84e378aed3a7f34ab9aaeeb31384451c2`.

No changes have been merged into the base branch. No real media, Premiere project, production service, or production secret has been accessed.


## 11. Work log — 2026-12-14

- Inspected the actual sync runner, audio offset estimator, EDL builder, V3 timeline contract, V3 project adapter, and FCP7 XML serializer.
- Confirmed that Timeline V3 and its XML serializer already support multiple typed video/audio tracks, but the current project contract permits only one `MAIN_VIDEO` track. Extra video lanes are overlays/B-roll, not a complete synchronized multicamera editing model.
- Confirmed the existing automatic pipeline still uses the legacy single-track EDL path. The separate project-timeline export path can serialize a validated V3 project, but the current audio sync runner does not create or populate that project.
- Updated the sync report to expose its true coverage: one representative recording per camera folder, per-camera audio-file counts, and the selected representative file paths. The report explicitly records that all files are not synchronized and timeline alignment has not been applied.
- Added a regression assertion for the representative-file coverage contract using synthetic metadata only.
- CI status for the newest commits remains unverified; no successful test run is claimed.

Next engineering gate: design a per-file synchronization result contract that handles split recordings, source time bases, missing/ambiguous overlaps, and confidence review. Only after that contract is tested should a dedicated multicamera project/timeline builder be connected to the V3 serializer.
