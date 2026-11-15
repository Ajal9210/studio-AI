# Studio AI full-system audit and recovery report

Date: 2026-11-16
Branch: feature/full-system-validation
Pull request: #13 (Draft)
Scope: repository evidence, synthetic tests and CI. The primary Windows workstation is offline.

## Executive result

Studio AI is a substantial local-first desktop/video workflow codebase with a web app and metadata-oriented Cloud API. It is not yet a production-complete autonomous AI editing product. The largest gaps are not the Admin page: the shared AI Core is not yet connected to the legacy production pipeline, semantic video understanding is not implemented, automatic camera alignment remains disabled, the eight profiles are not all behaviorally realized, and Premiere integration has not been validated inside the real application.

Provisional engineering-readiness score: **54/100**. This is a structured estimate of implementation and integration maturity, not a claim of production quality or a user-facing product rating. It will change as acceptance evidence is added.

## Scorecard

| Area | Score | Evidence and remaining gap |
|---|---:|---|
| Desktop application and project workflow | 70 | Project creation, media indexing, analysis and GUI workflow exist. Windows GUI cannot be rechecked while the workstation is offline. |
| AI Core orchestration | 35 | Contracts, state machine, registry and new sequential runner exist. Resume execution and real adapters are still missing; legacy pipeline remains active. |
| Media analysis / scene intelligence | 40 | Scene detection, stream inspection and heuristic visual quality scoring exist. No verified semantic event/action/person understanding or model-backed evidence pipeline. |
| Camera synchronization | 30 | Audio-envelope correlation and sync reports exist. Automatic timeline alignment is explicitly disabled; drift and difficult multi-camera cases need benchmark validation. |
| Eight creative profiles | 75 | Eight profile configurations now validate, including Motion Design. The profile catalogue does not prove all creative rules are applied by the live editing pipeline. |
| Timeline and Premiere package | 60 | EDL and V3 multi-track timeline foundations exist. Exporter support for all audio, transitions, color and motion constructs is incomplete. |
| Render manager / FFmpeg | 65 | Local render job planning, pinned tool validation and synthetic render/QC foundations exist. Hardware selection and all delivery paths are not fully validated. |
| Premiere Bridge / CEP | 25 | Authenticated loopback bridge and recovery logic exist. Real CEP installation, sequence semantics and Media Encoder export remain unverified. |
| Cloud API / worker | 70 | Account, device, task and licensing metadata APIs exist. Cloud task metadata is not the same as a complete, production-running desktop worker. |
| Web workspace | 65 | Current PR CI passes TypeScript, ESLint and production build. Product flows and backend coverage remain partial. |
| Licensing / updater / payments | 50 | Cryptographic entitlement and update primitives exist. Production deployment, payment webhooks, installer and rollback are not complete. |
| Tests / release readiness | 60 | Local desktop run previously reported 1,040 passed, 7 xfailed and one Tk GUI environment error; isolated GUI test passed. Cloud API reported 59 passed, 2 xfailed. Current full Python CI is still running after a CI import-path fix. |

## Verified test evidence

### Previous local workstation run (before shutdown)
- Root Python suite: 1,040 passed, 7 xfailed, 1 error.
- The error occurred while initializing Tk on the headless/GUI test environment.
- Re-running the affected GUI test in isolation passed: 1 passed.
- Ruff lint: passed.
- Strict Mypy target set: passed.
- Ruff format check: reported 38 existing formatting differences.
- Web production build was not locally verified.

These are historical local results, not a fresh run on the current PR head.

### Cloud API
- Full Cloud API test suite: 59 passed, 2 xfailed.
- The two expected failures concern terminal-task cancellation conflict behavior and read-only license lookup behavior. They remain explicit follow-up items.

### GitHub Actions on PR #13
- Web quality: TypeScript PASS, ESLint PASS, production build PASS.
- Desktop Python: first run failed during test collection because the repository root was missing from PYTHONPATH when tests imported the backend package. The workflow now sets PYTHONPATH to the GitHub workspace; the corrected run is pending.
- Cloud API: no final status is claimed for PR #13 until its own run is visible.

## New work in this branch

1. Added the eighth Motion Design project type/profile without renaming the seven legacy profile IDs.
2. Added synthetic coverage for the complete eight-profile catalogue, Motion Design timeline tracks and Motion Design project creation.
3. Added a sequential AI Core runner that:
   - resolves registered module dependencies;
   - enforces explicit lifecycle transitions;
   - validates the selected creative profile and approved SOURCE/OUTPUT roots;
   - creates a unique output-only job workspace;
   - writes SHA-256 source manifests and per-stage checkpoints;
   - validates declared output artifacts;
   - checks source integrity between stages and before completion;
   - supports progress callbacks and cooperative cancellation;
   - blocks delivery on required-module failure and records optional failures as warnings.
4. Added synthetic tests for success, required failure, optional failure, cancellation, source mutation, missing outputs, invalid stage plans and unknown profiles.
5. Added a GitHub Actions workflow for the desktop Python suite, Ruff and strict typing.

The runner is deliberately additive. It does not yet replace or silently change the existing run_auto_pipeline path.

## Blocking work before Phase 1 acceptance

- Implement safe resume from a persisted checkpoint. Revalidate the source manifest and every completed output artifact before skipping any stage.
- Register real adapters around existing media inventory, scene detection, sync, quality/selection, EDL/timeline and QC functions.
- Prove an end-to-end synthetic job through those real adapters, not only synthetic test adapters.
- Connect GUI START to the orchestrator only after compatibility and recovery tests pass.
- Add fault injection for process interruption, disk full, missing/corrupt artifacts and duplicate retry.
- Increase test coverage for GUI, media analysis, sync and backend modules; address xfails.
- Complete semantic model/provider adapters only behind explicit local/cloud privacy and cost controls.
- Validate Premiere CEP and Media Encoder on a real supported Windows installation before claiming full Premiere integration.

## Product boundaries that remain intentional

- Original media remains read-only. No source delete, move, rename, overwrite or upload.
- No production payments, paid AI provider calls, auto top-ups or hosting purchases.
- No unattended Premiere control, project save/close/restart or modification of an active unsaved session.
- No production deploy is performed by this PR.

## Repository and recovery state

- Work is preserved in GitHub branch feature/full-system-validation and PR #13.
- PR #13 is Draft and open. It is not merged or deployed.
- Owner Admin PR #11 remains separate and unmerged.
- Any changes that existed only in the powered-off workstation's unpushed working tree cannot be recovered from GitHub. This branch preserves the commits available remotely and all new work created after the shutdown.
