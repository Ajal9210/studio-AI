# Studio AI Required Architecture Updates

Status: approved implementation backlog
Target branch: work/required-architecture-updates
Base: main
Scope: safe implementation; no changes to source media or existing Premiere projects.

## Product invariants

1. Studio AI is an AI orchestration and Premiere bridge, not a standalone NLE.
2. Source media and existing Premiere projects are read-only by default. Never delete, move, rename, overwrite, or modify them without explicit user approval.
3. Generate new editable Premiere timeline/project outputs in a separate output location.
4. Final delivery rendering remains the responsibility of Premiere Pro / Adobe Media Encoder. FFmpeg may be used for analysis, probing, waveform/audio processing, or approved proxies, but must not silently take over final delivery export.
5. Run synthetic tests first. Real-media validation must use copied sample assets and a disposable Premiere project, never the user's working project.

## P0: Multicam synchronization correctness

### Required changes
- Replace frame-rounded offset estimation in the internal synchronization calculation with sub-frame/time-domain precision. Convert to frame positions only at the Premiere timeline serialization boundary.
- Retain sample-rate, time-base, frame-rate, and source-duration metadata. Do not infer drift from already frame-quantized offsets.
- Discover and process every eligible clip in each camera source, not only the longest representative clip.
- Build a per-clip/per-camera synchronization map with stable source identifiers, offsets, confidence, drift segments, and diagnostics.
- Handle 2–4 camera inputs. If the product requirement is configured for more cameras, make the limit configurable rather than silently dropping cameras.
- Detect and report low-confidence audio, silence, clipping, ambiguous matches, discontinuities, mixed frame rates, and insufficient overlap.
- Keep source files read-only and write reports/maps only to the designated output directory.

### Acceptance tests
- Sub-frame offsets are preserved until timeline generation.
- Drift tests at 23.976, 24, 25, 29.97, and 30 fps do not quantize away small drift.
- Multiple clips per camera folder are all represented; no clip is silently omitted.
- 2, 3, and 4 camera cases are covered, including mixed FPS and variable drift.
- Silence, noisy audio, repeated music, weak correlation, and insufficient overlap produce explicit low-confidence results rather than fabricated alignment.
- Source SHA-256 values remain unchanged.

## P0: Premiere timeline integration

- Define a versioned synchronization-map contract between analysis and Premiere bridge.
- Map every source clip to a Premiere media identity and timeline placement; validate missing/duplicate media identities.
- Support drift segments only where the Premiere timeline representation can preserve them accurately. Otherwise mark the result unsupported and request review; never flatten variable drift into a misleading constant offset.
- Generate a new editable timeline/project output. Do not edit the open user's project in place.
- Add preview/review approval before applying generated timeline changes.
- Keep automatic timeline alignment disabled until integration tests pass.

### Acceptance tests
- Round-trip tests validate timebase, sequence FPS, clip in/out points, offsets, and drift representation.
- A disposable Premiere project opens with all expected media and no missing-media references.
- Manual edits to the original project remain untouched.
- Integration failure leaves the original project and source media unchanged.

## P0: Render ownership and capability detection

- Separate capability discovery from runtime verification. A detected encoder is not considered runtime-verified until a disposable test encode/decode succeeds.
- Report CPU/GPU/encoder availability, test result, and failure reason independently.
- Keep final export on Premiere Pro / Adobe Media Encoder.
- If Premiere/AME is unavailable, prepare an export handoff/report and explain the blocker; do not silently switch final rendering to FFmpeg.
- FFmpeg use is limited to approved analysis/proxy/intermediate tasks and must be clearly labelled.

### Acceptance tests
- Hardware encoder capability is reported as detected, verified, or unavailable, never conflated.
- Runtime probe uses a temporary test asset and cleans up only its own temporary output.
- No final-delivery FFmpeg fallback is invoked.
- Export preparation produces a valid Premiere/AME handoff.

## P0: Creative profile consistency

The canonical profile set is:
- AI Wedding & Family
- AI Commercial
- AI Product
- AI Social Media
- AI Automotive
- AI Motion Design
- AI Events
- AI Custom

- Use stable profile IDs and a single canonical schema across desktop, orchestration, web, and tests.
- Add schema validation and a parity test that fails if a required profile is missing from any shipped profile registry.
- Keep profile configuration separate from claims of implemented capability: a profile entry does not imply the corresponding AI engine is complete.
- Preserve the ability to rename public-facing labels without changing stable IDs.

## P1: AI pipeline and creative intelligence

- Keep the user workflow simple: select media in Premiere and start the workflow.
- Break the monolithic desktop pipeline into explicit, observable stages with typed inputs/outputs, cancellation, checkpointing, and recoverable errors.
- Clearly distinguish heuristic analysis from model-backed semantic understanding.
- Add semantic event/person/action labels only when supported by actual model output and confidence; do not infer bride/groom/parents or emotional states from generic visual heuristics.
- Add review gates for uncertain or high-impact edit decisions.
- Make checkpoint recovery survive application restart, with versioned checkpoint data and safe resume validation.

## P1: Validation and release gates

- Run unit tests, regression tests, lint, type checks, and schema validation on the update branch.
- Add integration tests using synthetic fixtures and copied sample media.
- Run Premiere bridge tests against a disposable project on a test workstation.
- Record test environment, Premiere version, media FPS/audio format, results, and known limitations.
- Do not merge into main while required CI checks fail or while source-media immutability tests are missing.

## Delivery order

1. Inspect current main and candidate branch implementations; map each requirement to existing code.
2. Implement the synchronization precision and all-clips processing fixes with focused tests.
3. Implement the versioned sync-map contract and isolated Premiere timeline handoff.
4. Correct render capability semantics and enforce Premiere/AME final-export ownership.
5. Unify the eight creative profiles and add parity tests.
6. Run full regression and disposable Premiere validation.
7. Submit a reviewable pull request. Do not merge automatically.

## Safety note

This document records required changes and acceptance criteria. It does not claim that the implementation or real Premiere validation is complete. Existing user media and working Premiere projects must remain untouched.


## Implementation update — 2026-12-14

Implemented on this branch:
- Per-file synchronization graph contract. Pairwise edges retain source media IDs, frame offsets, confidence, and explicit status.
- Graph resolution uses the strongest-confidence paths, rejects disconnected media sets, and checks every measured edge for cycle consistency.
- Every audio-bearing source file is extracted independently. Pairwise matches are attempted across the indexed recordings; clips are not reduced to one longest representative file per camera.
- Per-file timeline placement converts mixed source FPS to sequence frames using rational arithmetic, trims negative starts, and allocates separate lanes for overlapping clips.
- The auto pipeline can convert a fully resolved sync report into a typed TimelineProject, export EDL V3, and serialize a separate multi-track FCP7 XML handoff. Original media and existing Premiere projects remain read-only.
- Synthetic unit tests were added for graph resolution, per-file placements, overlap lanes, the sync runner, and V3 XML export.

Still not complete / not yet accepted:
- Drift-segment estimation and correction. Current offsets are constant per file; variable drift is not represented.
- Robust overlap-window selection, ambiguity rejection based on absolute correlation quality, and scaling controls for large clip counts.
- Full real Premiere Pro import/open validation on a disposable workstation project.
- Bridge-side automatic import/application into an open Premiere session.
- Full repository pytest, Ruff, mypy and CI execution for the latest commit. The connected desktop workstations were offline during this work, and the latest commit had no associated GitHub check runs.
- Windows EXE/installer build and end-to-end release acceptance.

Release gate: keep PR #30 in Draft. Do not tag or publish Studio AI 1.1.0 until the remaining P0 validation gates pass.


## Cloud-only work update — 2026-12-14

Completed without access to either Windows workstation:
- Added a GitHub Actions quality workflow pinned to Python 3.12 and the repository lockfile. It runs Ruff across desktop/backend/tests, strict mypy checks for licensing/updater service code, and the full pytest suite with the configured coverage threshold.
- Aligned all eight creative profile display names with the approved product catalogue while preserving their stable profile IDs and existing profile configuration.
- Changed the trial entitlement contract from five days to three days across the shared claims model, server issuer, duplicate-claim response, tests, licensing contract, ecosystem architecture and README. The test now explicitly locks the three-day duration.
- Updated README profile count and catalogue description.

Validation status:
- GitHub accepted the workflow and source/documentation commits on this PR branch.
- GitHub Actions started the quality workflow and a retry for the code commit, but both attempts ended as failure before any steps were reported. The job-step endpoint returned an empty list and the log artifact was unavailable. This is an unclassified runner/workflow-start failure, not evidence that pytest, Ruff or mypy passed or failed; code checks remain unverified.
- No local Python environment, Windows installer, Premiere Pro instance or disposable Premiere project was available. Those acceptance tests remain open.
- Variable-drift estimation/correction and robust overlap scoring remain unimplemented. Constant-offset sync must not be represented as drift-corrected.

The PR remains Draft and the main branch remains untouched. Do not release Studio AI 1.1.0 until all remaining P0 gates pass.


## Multicam precision update — 2026-12-14

Additional implementation committed:
- Pairwise sync graph edges now retain measured offsets in seconds. Graph path resolution and cycle-consistency checks operate in seconds; sequence-frame rounding is deferred until the timeline placement boundary.
- Timeline placements retain both the precise measured offset and the final sequence-frame offset. Negative starts trim source frames from the precise time value.
- Audio matching now scores each lag using overlap-window Pearson normalization instead of raw correlation sums. It requires a minimum overlap duration/ratio and a minimum absolute peak-correlation score; weak or unrelated matches are marked low-confidence.
- Added synthetic tests for sub-frame graph resolution, positive and negative sub-frame timeline placement, insufficient overlap, and unrelated audio.

Still open:
- Variable drift estimation/correction within a recording. This update preserves constant sub-frame offsets only; it does not claim drift correction.
- Large-set candidate pruning, overlap-window selection at scale, and benchmark-based performance limits.
- A successful full CI run and Windows/Premiere acceptance.


## Real-test preparation update — 2026-12-14

Preparation artifacts added; no real media has been staged or processed:
- `tools/real_test_preflight.ps1` performs read-only Windows/Python/uv/FFmpeg/FFprobe/Premiere/CEP and free-space checks. Its explicit Stage action copies only a caller-selected file list to a new external test folder, verifies SHA-256 before/after copy, and can baseline a protected original Premiere project. Verify checks the source copies and protected project again.
- The staged test folder is split into isolated `source`, `output`, and `evidence` roots. The script rejects an existing destination, source-tree nesting, repository nesting, drive-root targets, unsupported files, duplicate paths, and reparse points.
- `tools/build_real_test_inventory.ps1` verifies the pinned FFprobe executable against the repository VERSION.lock, probes only the staged media, verifies staged file hashes before/after probing, and writes the exact read-only inventory schema expected by `studio-ai ingest build`.
- `docs/REAL_TEST_READINESS.md` defines the disposable Premiere project workflow, job-local configuration, doctor/ingest/auto commands, 14 acceptance tests, stop conditions, evidence retention, and release gates.
- `docs/templates/REAL_TEST_REPORT.md` provides the structured environment, media, sync, timeline, Premiere, integrity and defect report.
- GitHub Actions now has a Windows PowerShell parser job for both preparation scripts. The workflow has not yet produced a visible run for the latest commit, so script syntax and runtime behavior remain unverified on Windows.

No software was installed, no registry setting was changed, Premiere was not launched, and no real media or Premiere project was accessed. This is a prepared runbook and tooling package, not evidence that the real test has passed.


## Implementation update — 2026-12-16

- Added windowed audio-clock drift diagnostics for pairwise multicamera recordings.
- Drift is measured at multiple points across the shared recording interval and summarized as ppm plus per-window offset/confidence.
- Variable drift or unreliable local measurements block constant-offset timeline-plan generation and require manual review.
- Short overlaps are reported as `insufficient_data` and block timeline-plan generation, not as a stable clock.
- Automatic drift correction/time-warp and variable-speed Premiere serialization remain unimplemented release gates.
