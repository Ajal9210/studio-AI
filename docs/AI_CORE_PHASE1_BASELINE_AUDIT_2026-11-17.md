# AI Core Phase 1 baseline audit

Date: 2026-11-17
Branch audited: beta/windows-desktop-distribution
Audit method: read-only GitHub source inspection
Code changes to audited branch: none
Runtime tests executed in this audit: none

## Executive result

Phase 1 has a real additive orchestration foundation. The repository contains immutable Pydantic contracts, a state-transition validator, a dependency registry, a sequential runner, source-integrity manifests, safe output writing, and a Desktop adapter that wraps the existing automation pipeline.

**Phase 1 acceptance is NOT VERIFIED.** The current Desktop adapter is a thin orchestration wrapper around one monolithic run_auto_pipeline call. It is not yet a set of independently scheduled AI Core capabilities. The current Quality Inspector is not a separate registered module with structured QC findings and repair proposals. CI runner failures mean the checked-in tests have not been demonstrated as passing in this audit.

## 1. Module dependency map

| Capability | Current code / evidence | Classification | Remaining work |
|---|---|---|---|
| Job contracts | src/wedding_editor/orchestration/contracts.py | Implemented foundation | Tighten options and decision contracts |
| State machine | src/wedding_editor/orchestration/state_machine.py | Implemented foundation | Verify complete transition matrix in executable tests |
| Module registry | src/wedding_editor/orchestration/registry.py | Implemented foundation | Add profile-aware capability resolution |
| Sequential runner | src/wedding_editor/orchestration/runner.py | Implemented foundation | Strengthen resume artifact integrity and durable recovery |
| Desktop adapter | src/wedding_editor/orchestration/desktop_pipeline.py | Partial integration | Split monolithic pipeline into independently reported stages |
| Media inventory | Existing ingest/index path called by run_auto_pipeline | Existing capability, adapter-wrapped | Give it a first-class module contract and evidence |
| Scene detection | Existing analysis path called by run_auto_pipeline | Existing capability, adapter-wrapped | First-class result, confidence and evidence |
| Audio sync analysis | Existing sync path called by run_auto_pipeline | Partial capability | Benchmark offset/drift; automatic timeline alignment remains disabled |
| Creative planning / shot decisions | Existing deterministic edit-decision path | Partial capability | Not semantic Creative Director; add explainable profile plan |
| Timeline / EDL | Existing EDL builder and XML export | Existing capability | Verify editable round-trip and effect mappings |
| Quality Inspector | quality_report.json produced by existing pipeline | Partial / not independent | Separate QC module, typed findings, severity, repair proposals and post-repair recheck |
| Checkpoint / source integrity | ManifestSession and JobCheckpoint | Implemented foundation | Hash and verify each completed output artifact on resume |
| Premiere Bridge | Existing bridge and explicit confirmation path | Partial integration | Real Premiere acceptance remains NOT RUN |
| Render execution | Separate local render workers | Separate subsystem | Keep outside Phase 1 automatic execution; require explicit approval |

## 2. Current Desktop orchestration sequence

The adapter registers four modules:

1. inventory_preflight -> INGESTING
2. desktop_auto_pipeline -> QUALITY_CHECK
3. review_package -> READY_FOR_REVIEW
4. export_preparation -> EXPORT_PREPARATION

The second module calls the existing run_auto_pipeline, which performs multiple internal activities and writes sync, shots, quality, edit-decision, EDL, Premiere XML, render-job and auto reports. Those activities are not individually registered with the orchestrator, so progress, retries, dependency selection and failure attribution are coarse-grained.

The adapter prepares a Premiere import package but explicitly does not launch Premiere or execute a render. Review approval gates export preparation. This is a useful safety boundary and must be preserved.

## 3. Verified design strengths

- Contracts are frozen Pydantic models with extra fields forbidden.
- Job source and output roots must be absolute and must not overlap.
- Stage artifact references reject absolute paths, drive syntax and traversal.
- Registry resolves dependencies deterministically and rejects duplicate registrations, missing modules and cycles.
- Runner validates source paths against SOURCE policy and writes into a job-specific OUTPUT workspace.
- Source manifest is checked before completion and on resume.
- Resume requires a persisted WAITING_FOR_USER checkpoint, matching job/profile/policy and an unchanged source manifest.
- Declared output references are resolved under the job workspace and must exist as files.
- Required stage failures block delivery; optional stage failures are downgraded to warnings.
- User approval is required before export preparation.
- The current adapter states that Premiere launch and render execution are not started.

## 4. Gaps and risks to close

### P1: Desktop pipeline is too coarse-grained

The orchestration registry currently exposes only four modules. Media inventory, scene detection, synchronization, shot selection, timeline assembly, package export and QC are hidden inside one call. This prevents the orchestrator from accurately reporting each capability and applying profile-specific dependencies.

**Required change:** introduce small adapters for existing functions, one capability per module, without rewriting the algorithms. Keep run_auto_pipeline as the compatibility path until parity tests pass.

### P1: Quality Inspector is not an independent orchestrated capability

The Desktop adapter consumes the existing quality_report.json but does not register a dedicated QC module. There is no demonstrated typed QC report with structural/media/sync/audio/render/policy findings, severity, evidence references, safe repair actions and post-repair validation.

**Required change:** define a versioned QCReport, QCFinding and RepairProposal contract. Deterministic reversible repairs may be automated; ambiguous or creative decisions must wait for user review. QC must block delivery for required integrity failures.

### P1: Resume validates output existence, not content identity

On resume, _verify_output_refs checks that each declared output resolves inside the job workspace and is a file. The checkpoint does not persist per-artifact content digests, so a replaced-but-still-present output is not distinguished from the original completed artifact.

**Required change:** persist SHA-256 and size for every completed output artifact, then revalidate both before skipping a completed stage. Reject symlinks and unexpected artifact types as appropriate.

### P1: User decision context is underspecified

WAITING_FOR_USER exists as a resumable state, but the checkpoint contract has no structured decision request describing the blocking question, reason, allowed choices, permission scope or affected stage.

**Required change:** add a versioned, privacy-safe UserDecisionRequest contract. Ask only for blocking permissions or genuinely ambiguous identity/creative choices. Do not ask for routine confirmations between deterministic stages.

### P1: Request options are not strictly typed

JobRequest.options is currently dict[str, Any], although the design calls for strictly validated profile/module options. This weakens schema guarantees and makes arbitrary option payloads possible.

**Required change:** use versioned, allowlisted option models per profile/module; reject unknown keys and executable values.

### P2: Profile dependency resolution is not connected to Desktop plan

The registry supports dependency ordering, but the Desktop adapter registers a fixed four-module sequence rather than resolving a declared capability graph for the selected profile and detected media.

**Required change:** add a profile capability manifest with required/optional modules and conditions. Preserve all legacy profile IDs.

### P2: Stage-level confidence and evidence are sparse

The Desktop adapter's stage results do not consistently populate confidence or detailed evidence references. A generic success status is not enough to claim semantic understanding or sync correctness.

**Required change:** attach actual evidence, implementation version, measured confidence where available, and explicit unsupported/unknown status. Never fabricate confidence.

## 5. Test inventory and execution status

The repository contains synthetic tests for:
- contract validation and serialization;
- safe relative artifact references;
- state transitions;
- dependency ordering;
- required and optional module failure;
- cancellation at stage boundaries;
- source mutation detection;
- missing output rejection;
- review approval and resume;
- source-manifest mismatch on resume.

These tests are present in source. They were **not executed by this read-only audit**. The current GitHub Actions runner issue (runner_id=0, empty steps) prevents using recent workflow failures as test results. Therefore all runtime acceptance claims remain NOT VERIFIED until a runner actually executes the jobs and artifacts/logs are available.

## 6. Phase 1 implementation order

1. Keep existing public APIs and run_auto_pipeline unchanged.
2. Add strict typed options and structured user-decision contracts.
3. Add per-artifact SHA-256/size evidence and resume verification.
4. Split the Desktop monolith into adapters for inventory, scene analysis, sync analysis, edit decisions, timeline/EDL, package export and QC.
5. Add the standalone AI Quality Inspector contract and deterministic repair proposal flow.
6. Add profile-to-capability dependency manifests while preserving legacy profile IDs.
7. Add synthetic integration tests for the full adapter graph, resume corruption, source immutability and QC delivery blocking.
8. Execute targeted tests, full Python tests, lint/type checks and Windows package build on a working runner.
9. Only then mark Phase 1 acceptance PASS.

## 7. Safety and release status

- No source media was accessed or modified during this audit.
- No code on the audited branch was changed.
- No local workstation test, Premiere import, render, cloud upload, paid provider call, deployment or release was performed.
- Do not merge or release on the basis of this static audit.
