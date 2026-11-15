# Studio AI integration baseline audit

**Date:** 2026-11-15  
**Purpose:** Phase 1 baseline and branch-integrity review  
**Repository:** Ajal9210/studio-AI  
**Audit base:** `feature/device-worker-lease-recovery`  
**Change scope:** Documentation only. No application source files, user media, Premiere projects, credentials, or production services were changed.

## Executive result

Phase 1 is **partially complete**. The current web/cloud/device branch ancestry is understood, recent targeted CI is green, and several independent workstreams have been identified. Integration is **BLOCKED** pending review of divergent work branches and confirmation of the exact PR #1 head/base relationship.

No PR was merged and no branch was force-pushed, reset, cleaned, or overwritten.

## Branch ancestry and comparisons

GitHub compare results at audit time:

| Base | Head | Status | Ahead | Behind | Meaning |
|---|---|---:|---:|---:|---|
| `main` | `feature/site-workspace-entry-flow` | ahead | 28 | 0 | Site/cloud feature branch is based directly on main |
| `feature/site-workspace-entry-flow` | `feature/device-worker-lease-recovery` | ahead | 28 | 0 | Device/lease branch contains the site branch plus 28 commits |
| `main` | `feature/device-worker-lease-recovery` | ahead | 56 | 0 | Current integration candidate is 56 commits ahead of main |
| `feature/device-worker-lease-recovery` | `work/main-abdulloh-integration` | diverged | 41 | 44 | Abdulloh integration work is not a fast-forward; review required |
| `feature/device-worker-lease-recovery` | `work/abdulloh-cep-e2e-validation` | diverged | 32 | 49 | CEP/E2E work is divergent; review required |
| `feature/device-worker-lease-recovery` | `feature/cloud-web-desktop-integration` | behind | 0 | 43 | Older cloud/web branch; do not merge into current candidate |
| `feature/device-worker-lease-recovery` | `work/integration-handoff-review` | diverged | 20 | 49 | Separate Premiere handoff review branch; review required |

Additional remote branches observed:
- `feature/multicam-sync-core`
- `work/abdulloh-render-capabilities`
- `work/abdulloh-sync-validation`
- `work/main-bridge-handoff-package`
- `work/main-safe-xml-export`
- `work/main-sync-bridge-contract`
- `work/opencode-fix-metadata`

These branches are not assumed to be obsolete. Their commits must be mapped to the intended PR/workstream before integration.

## Open draft pull requests

### PR #1: Integrate Abdulloh licensing and Premiere Bridge work
- URL: https://github.com/Ajal9210/studio-AI/pull/1
- State: open draft, not merged.
- Scope described in PR: helper-PC Premiere Bridge pairing, signed-license runtime, handoff validation, read-only QC, multicam XML, licensing API and plan/feature drafts.
- PR description reports targeted tests: 84 Python tests, 3 subtests, 5 CEP Node tests, compileall and diff-check passed.
- Explicitly not tested in that report: real Premiere import, billing, server activation, and user-media/render test.
- Exact PR head/base refs were not exposed by the available PR search response during this audit. Do not infer them from branch names.

### PR #6: Harden device task scheduling and worker lease recovery
- URL: https://github.com/Ajal9210/studio-AI/pull/6
- State: open draft, not merged.
- Base: `feature/site-workspace-entry-flow`
- Head: `feature/device-worker-lease-recovery`
- Adds ready-device reservation, single active task/device, capability filtering, 10-minute leases, heartbeat lease refresh, expired-work recovery, release behavior, regression tests and SQL migration.
- Payload safety remains metadata-only; no original media upload or paid provider calls.

## Verified CI evidence

GitHub Actions logs retrieved during this audit:

| Workflow | Result | Exact test evidence |
|---|---|---|
| Cloud API safety tests | success | 53 passed, 4 warnings, 6.66 s |
| Desktop Cloud Connector tests | success | 11 passed, 0.39 s; compile step passed |

These are targeted CI suites, not a full-repository or end-to-end acceptance result.

## Workstream evidence from existing project reports

The branch `work/abdulloh-cep-e2e-validation` contains dated project reports and synthetic test records:
- Premiere handoff exporter and independent XML/manifest validators have synthetic validation evidence.
- Bridge preflight receipt and explicit-confirmation gates are documented.
- CEP client mock tests and local Bridge HTTP lifecycle tests use synthetic temporary SOURCE/OUTPUT folders.
- Existing status report records 959 unit tests on its then-current work branch, plus targeted static checks.
- The real-test register explicitly marks Premiere API compatibility, CEP installation/lifecycle, actual XML import, timeline parity, media identity, audio behavior, Windows DPAPI and licensing/billing lifecycle as requiring real-environment tests.

These results belong to that report's specific branch and commit context. They must not be attributed automatically to the current device-worker branch.

## Integration blockers

1. **PR #1 ancestry:** retrieve exact head/base refs and compare the PR head with current integration candidate.
2. **Divergent work branches:** `work/main-abdulloh-integration`, `work/abdulloh-cep-e2e-validation` and `work/integration-handoff-review` have non-fast-forward divergence. Review file-level changes and commits before any merge.
3. **Desktop task execution:** Cloud API claim/complete/fail endpoints exist, but a production-safe desktop worker loop and allowlisted handlers are not yet demonstrated by the targeted connector CI.
4. **Admin authorization:** current User model has no staff role field, and no admin API router was found in the reviewed Cloud API structure.
5. **Web verification:** Next.js pages exist for studio, workspace, account and devices. Web production build/lint and full authenticated browser-to-API flow were not verified in this audit.
6. **Real Premiere tests:** must remain explicitly gated and use a disposable test project. No real Premiere launch/import is authorized by this audit.

## Phase 1 exit criteria

- [x] Confirm current site branch is an ancestor of device-worker branch.
- [x] Confirm current device-worker branch is 56 commits ahead of main.
- [x] Identify open draft PR #1 and #6.
- [x] Retrieve targeted Cloud API and Desktop connector CI logs.
- [x] Identify divergent work branches.
- [ ] Confirm PR #1 exact head/base and map all its commits.
- [ ] Review conflicts and unique files in the Abdulloh/CEP and handoff branches.
- [ ] Run full desktop, web build/lint, and cross-component tests on a single reviewed integration candidate.
- [ ] Produce a merge recommendation for each PR/branch; do not merge automatically.

## Safety and operating decisions

- Keep all original photo, video, audio and Premiere project files local and read-only.
- Never delete, move, rename, overwrite, or upload original media without explicit approval.
- Use synthetic fixtures and temporary output-only folders for automated validation.
- No paid provider calls, billing, deployment, or production activation.
- No force-push, reset, clean, automatic merge, or modification of another worktree.
- Real Premiere/CEP tests require separate explicit user approval.

**Conclusion:** The current web/cloud/device branch is a valid integration candidate for continued review, but the broader Studio AI integration is not ready to merge. Phase 1 remains open until PR #1 ancestry and the divergent workstreams are reconciled and the full candidate test matrix is run.


## Additional PR #1 patch review

The PR changed-file list and selected patches were inspected. Review findings:

- Desktop Bridge credential storage uses Windows DPAPI for the local Bridge credential file. The real Windows DPAPI behavior remains untested (RT-16).
- Signed-license verification is designed to fail closed. The checked-in publisher public-key map is empty, so production activation cannot succeed until a trusted public key is provisioned through the release process.
- Desktop GUI requires exactly one configured SOURCE root before starting the Bridge and asks for confirmation before adding an import command. CEP asks for a second explicit confirmation before importing.
- The CEP extension currently persists the local Bridge bearer token in browser `localStorage` and auto-connects on panel load. This is a security hardening item: localStorage is not OS-protected like the Desktop DPAPI store. Before production, replace this with an approved protected pairing flow or document and accept the threat model; at minimum, ensure Forget Pairing/revocation and token rotation are tested.
- The Premiere host snapshot reads sequence and media-path metadata only. Real Premiere API field compatibility remains unverified.
- Web account/device pages were changed to use the same-origin `/api/v1` path; Next.js rewrites proxy to Cloud API. This is structurally appropriate, but web build and browser auth flow were not run.
- The PR's full base/head refs could not be retrieved through the available PR metadata interface. The changed-file list does not exactly match any candidate branch comparison checked. Therefore the PR's merge-base and conflict status remain **unverified**. Do not infer its head/base from the similar branch names.

## Revised Phase 1 status

- Branch ancestry for the site/device PR #6 path: **verified**.
- Targeted CI evidence: **verified**.
- PR #1 changed files and selected security-sensitive patches: **reviewed**.
- PR #1 exact head/base and merge-base: **blocked / not exposed by available metadata**.
- Full candidate regression and web build: **not run**.
- Phase 1: **IN PROGRESS**, not complete.

## Immediate next action

Obtain PR #1's exact head/base refs from GitHub's pull-request page or repository maintainer view, then compare those refs against the reviewed integration candidate. Until that is known, keep PR #1 draft and do not merge it.


## Phase 1 follow-up: PR #1 ancestry and candidate validation

The exact PR #1 metadata was subsequently confirmed:

- Base: `feature/cloud-web-desktop-integration` at `34210e7cdb47f3a398545459d69ee2e80386eb81`.
- Head: `work/main-abdulloh-integration` at `04bed821c1bb8da4c90468d0ced0e6428fb621ff`.
- PR #1 remains an open draft. PR #6 remains an open draft.
- PR #1's base is an older Cloud/Web branch, not the current device-worker baseline.
- PR #1 and the current device-worker branch have a shared merge base at `e016dd98379c1e192e79673615a0119a13697e3f`.

A separate integration candidate was assembled:
- Branch: `work/phase-1-integration-candidate`.
- PR: https://github.com/Ajal9210/studio-AI/pull/8 (draft).
- Current candidate preserves the current Cloud/Web versions of shared files and manually combines the shared GUI file so Bridge runtime capabilities are advertised only while the Bridge is active.
- PR #1 and PR #6 remain unchanged and unmerged.

### Integration-specific fixes and test findings

- The Windows-only `ctypes.WinDLL` initialization in `pinned_tools.py` was deferred until Windows runtime use. This allows safe module import on non-Windows systems while keeping exclusive pinned-handle operations Windows-only.
- Added a platform import regression test.
- Updated GUI tests to reflect signed-license gating and the new two-stage handoff preflight/confirmation flow.
- Added a clear status message when no handoff manifest is selected.
- Full desktop tests are now run on Windows, where Win32 and Tk APIs are available. Tcl/Tk library paths are configured explicitly in CI.

### Latest observed CI before the final fixture-only adjustment

| Check | Result |
|---|---|
| Web ESLint + Next.js production build | success |
| Cloud API tests | 53 passed, 4 warnings |
| CEP Bridge Node tests | success |
| Desktop Cloud Connector targeted tests | success |
| Full Windows desktop suite | 1006 passed, 1 skipped, 3 subtests passed; one GUI fixture token-string assertion failed |

The single remaining desktop test failure was a synthetic test-fixture token mismatch, not a production code failure. The fixture was corrected in the latest candidate commit; final CI for that commit is pending.

### Remaining production blockers

1. The signed-license trusted public-key map is empty by default. Production activation requires trusted publisher public keys.
2. PR #1 does not implement the server-side signed-license issuance/activation API described by its design drafts.
3. CEP currently persists its Bridge bearer token in extension localStorage. Replace or explicitly harden this before production.
4. Real Premiere import, sequence snapshot/QC, Windows DPAPI behavior on a real user machine, and media-identity checks still require controlled real-environment tests.
5. Full website-to-desktop task execution and result return are not yet verified.

**Revised Phase 1 status:** branch ancestry and the isolated integration candidate are established; targeted CI and Web build pass. Phase 1 remains open until the latest full Windows suite passes and PR #8 receives final review. No PR has been merged.
