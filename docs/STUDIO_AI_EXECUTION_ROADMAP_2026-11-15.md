# Studio AI execution roadmap and work sequence

Date: 2026-11-15
Owner: Studio AI project
Active execution device: Abdulloh helper PC
Integration policy: branch-based, manual review, no auto-merge

## Operating rules

1. All independent coding, documentation, static analysis, and synthetic tests run on Abdulloh.
2. The main PC is not required for helper-side work and must not be used as a shared writable workspace.
3. Every task is committed on its own named work branch and pushed to the private GitHub repository.
4. Never force-push, reset, clean, auto-merge, or overwrite another worktree.
5. Original SOURCE media is read-only. No source deletion, move, rename, overwrite, or upload.
6. Use synthetic media and temporary folders for tests. Verify source hashes before and after.
7. Do not install CEP, modify registry, launch Premiere, import a real project, or run real-media tests without explicit user permission.
8. A queued Bridge command is not proof that Premiere imported successfully. A host response is not proof that the resulting sequence is correct.
9. Report test scope and limitations honestly. Keep human approval gates visible.

## Ordered execution plan

### Phase 1. Baseline and branch integrity
- Verify helper branch, clean tree, upstream, commit ancestry, and remote branches.
- Compare integration branch changes without touching the original main-PC worktree.
- Keep a written status report with exact commits and tests.

Acceptance: clean helper branch, no force push, no automatic merge, all source workspaces untouched.

### Phase 2. Premiere Bridge and CEP safety
- Validate token-authenticated loopback routes.
- Validate preflight receipt creation, explicit confirmation, queueing, polling, cancellation, and result recovery.
- Reject raw XML commands and any command without a valid receipt and confirmation flags.
- Exercise CEP client logic with Node mocks and Bridge HTTP server with synthetic OUTPUT/SOURCE folders.

Acceptance: bypass attempts rejected, no import on connect/poll, import host call only after final click, synthetic source hashes unchanged.

Status: synthetic HTTP lifecycle and CEP client tests are implemented.

### Phase 3. Read-only Premiere host diagnostics
- Add a read-only sequence snapshot function to the ExtendScript host.
- Probe sequence name, timebase, frame-size metadata, video/audio tracks, clip start/end/in/out, and media paths defensively.
- Return structured JSON and tolerate unsupported Premiere fields.
- Add mocked ExtendScript tests; do not launch Premiere.
- Keep import and QC as distinct actions.

Acceptance: snapshot is read-only, malformed or missing metadata does not crash, no import/save/relink/trim/rename calls, tests prove zero mutation calls.

Status: read-only `inspectActiveSequence()` prototype implemented in `premiere-extension/host.jsx`. Four mocked host tests pass. Contract documented in `docs/premiere-sequence-snapshot-contract.md`. Actual Premiere API/version compatibility remains unverified; the host function is not yet wired into the CEP UI or Bridge QC endpoint.

### Phase 4. Post-import QC integration
- Bind QC receipt to exact Bridge command ID, preflight receipt ID, and confirmed XML SHA-256.
- Compare sequence FPS/timebase, track counts, clip counts, media identity, durations, and offsets.
- Derive summary state: PASS, REVIEW_REQUIRED, or FAIL.
- Mismatches produce a report only. Never auto-repair or save the Premiere project.

Acceptance: deterministic QC results, stale receipts rejected, mismatches never modify project or media.

### Phase 5. Multicam synchronization and timeline handoff
- Validate 2–3 camera sync reports, confidence windows, drift, and uncertain ranges.
- Accept only verified Sync Maps for XML generation.
- Reject non-zero drift or variable segment offsets until the timeline model supports safe retiming.
- Verify camera paths and SHA-256 before/after package creation.

Acceptance: synthetic multicam timeline matches approved Sync Map; unsupported drift is rejected, originals unchanged.

### Phase 6. AI Editor and creative profiles
- Audit shared AI Core, analysis runner, edit decisions, creative profiles, and EDL builder.
- Keep profile-specific behavior as configuration and strategy, not duplicated AI engines.
- Profiles: Wedding, Commercial, Product, Social Media, Automotive, Motion Design, Events, Custom.
- Confirm that AI proposes edits and produces an editable timeline; Premiere remains downstream editor/render target.

Acceptance: profile contracts, deterministic synthetic examples, no hidden wedding-only assumptions in shared core.

### Phase 7. GUI and user workflow
- Audit current GUI against product requirements and selected interface direction.
- Connect project selection, media analysis, profile selection, creative plan, timeline review, handoff preflight, and QC reporting.
- Surface safety policy and import confirmation clearly.
- Keep long-running operations cancellable and logs accessible.

Acceptance: synthetic GUI workflow covers one complete project without touching real media or launching Premiere.

### Phase 8. Render Manager
- Audit render plan, EDL adapter, filtergraph, executor, presets, audio mix, and error recovery.
- Preserve Premiere/AME as optional downstream render path; FFmpeg remains isolated fallback where configured.
- Never interrupt active Premiere or Adobe Media Encoder sessions.
- Helper PC is not a render node because its hardware is unsuitable.

Acceptance: synthetic render validation, output-only writes, failure recovery, source hashes unchanged.

### Phase 9. Full regression and release readiness
- Run unit, integration, static, CLI, and synthetic GUI suites.
- Separate environment-only Tk failures from product failures; do not hide them.
- Audit secrets, protected paths, logs, package contents, and updater/licensing contracts.
- Produce a final readiness report with PASS/WARN/BLOCKED per subsystem.

Acceptance: no unresolved critical safety issue; all limitations and manual gates documented.

### Phase 10. Controlled integration
- Review each work branch and merge only after explicit approval.
- Pull fast-forward only into a clean integration worktree.
- Do not merge directly into main without user authorization.
- Keep the original main-PC worktree and its unrelated local connector changes intact.

## Immediate next tasks

1. Complete the mocked read-only ExtendScript snapshot tests.
2. Validate the snapshot schema and add edge cases for unsupported track/clip metadata.
3. Add a Bridge-side QC receipt endpoint only after the snapshot payload contract is stable.
4. Continue multicam and AI Core audits in parallel only when files do not overlap.
