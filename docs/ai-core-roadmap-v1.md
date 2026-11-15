# KARIMOV PRODUCTION AI EDITOR — AI Core Roadmap v1

Status: Product architecture plan (approved direction; implementation not yet implied)
Date: 2026-11-15
Repository: `D:\Projects\wedding-ai-editor`

## 1. Product goal

Build one universal, local-first AI video editing system. The user selects source media, chooses one of eight creative profiles, and presses **START**. The system performs the media analysis, synchronization, creative planning, editing, quality checks and project preparation with minimal manual intervention.

The result must be an editable timeline/project, not only a flattened video file. The user retains final creative control and may revise any decision.

Adobe Premiere Pro is a downstream NLE integration and optional delivery/render target. It is not the AI system's reasoning core.

## 2. Confirmed product principles

1. One shared AI Core serves all eight profiles.
2. Each profile supplies its own creative rules, scene/story logic, pacing, track layout, graphics and delivery defaults.
3. START initiates an autonomous pipeline. The application asks the user only for genuinely blocking decisions, permissions or ambiguous identity/creative choices.
4. The AI must distinguish observed source footage from generated/illustrative content. Generated content is optional, separately stored and clearly identified.
5. Original photo, video and audio files are immutable: never delete, move, rename, overwrite or modify them.
6. Projects and media analysis remain local-first. No source media, thumbnails, transcripts, project files or source paths are sent to licensing/web services.
7. The application must save checkpoints and recover safely after interruption.
8. Uncertain analysis is marked with confidence and surfaced for review; the AI must not fabricate missing real-world events.
9. Each feature is described as implemented only after code, tests and acceptance evidence prove it.

## 3. Shared architecture

```text
User: select media + choose profile + START
                  |
                  v
           AI Core Orchestrator
                  |
     +------------+-------------+
     |            |             |
 Media Analyzer  Scene       AI Sync
                 Intelligence
     |            |             |
     +------------+-------------+
                  |
          AI Creative Director
                  |
           AI Editing Engine
                  |
      +-----------+------------+
      |           |            |
   Audio       Text         Motion
   Engine      Engine       Engine
      |           |            |
      +-----------+------------+
                  |
        AI Quality Inspector
                  |
       Editable project/timeline
                  |
       Premiere Bridge / Render
```

AI Core is an orchestrator and contract boundary, not one giant model. It may coordinate deterministic code, computer-vision models, speech/audio models, local models and optional remote AI providers through replaceable adapters. Provider choice, licensing, hardware requirements and privacy policy must be evaluated before enabling any remote provider.

### 3.1 AI Core responsibilities

- Project/job lifecycle, cancellation, checkpoints and recovery.
- Profile resolution and validation.
- Dependency planning: run only modules required by the selected profile and detected media.
- Task scheduling, progress, logs, structured results and confidence.
- Typed contracts between analysis, creative planning, timeline generation and QC.
- Safe source access and isolated output management.
- Model/provider selection through capability-based adapters, not hard-coded vendor calls.
- Human review gates for low-confidence or irreversible/identity-sensitive decisions.

### 3.2 Shared module catalogue

| Module | Responsibility | Main output |
|---|---|---|
| AI Media Analyzer | Read-only inventory, metadata, streams, duration, FPS, audio layout, integrity checks | Media manifest |
| AI Scene Intelligence | Shot boundaries, scene/event classification, people/object/action cues, visual quality and confidence | Scene/shot index |
| AI Synchronization | Camera grouping, waveform correlation, shared sound/visual anchors, offset and drift estimation | Sync map + confidence |
| AI Creative Director | Profile-specific story, pacing, priorities, sequence and creative brief | Versioned edit plan |
| AI Editing Engine | Select/reject shots, trim, order, tracks, transitions and timeline assembly | Editable EDL/timeline |
| AI Audio Engine | Speech/music/SFX analysis, beat and pause cues, mix and loudness targets | Audio plan |
| AI Text Engine | ASR, speaker/time-aligned captions, titles and credits | Editable text/caption tracks |
| AI Motion Engine | Motion graphics, typography, keyframes, overlays and optional generated assets | Motion/graphics assets |
| AI Quality Inspector | Structural, media, sync, audio, render and policy validation | QC report + repair actions |
| AI Recovery | Checkpoint, resume, idempotency and safe rollback of generated outputs | Recovery state |

## 4. Eight creative profiles

Profiles are configuration/strategy modules, not separate applications or separate AI Cores. Only the selected profile's specialized analysis and creative rules are activated. Shared capabilities such as media inventory, scene understanding, synchronization and QC are reused.

| User-facing profile | Creative specialization |
|---|---|
| AI Wedding | Wedding/family event story, emotional pacing, separate bride/groom preparations, ceremony/reception, multicamera and speech/reaction coverage |
| AI Commercial | Brand message, audience, hook, proof, call-to-action, campaign variants |
| AI Product | Product identity, detail shots, feature sequence, clean studio/lifestyle presentation |
| AI Social Media | Platform-specific aspect ratio/duration, hook, retention pacing, captions and safe zones |
| AI Automotive | Vehicle identity, movement, tracking shots, speed/rhythm, sound design and cinematic motion |
| AI Motion Design | Graphic-led compositions, typography, shape animation, keyframes, transitions and motion systems |
| AI Events | Concert/event coverage, stage, performers, crowd, highlights, speech and reaction continuity |
| AI Custom | User-defined brief; may compose permitted shared/profile modules without silently changing project settings |

### 4.1 Existing profile IDs and migration

The current repository config contains seven legacy IDs: `wedding_cinematic`, `event_documentary`, `commercial_brand`, `product_showcase`, `social_reels`, `automotive_dynamic`, `custom_flexible`. Preserve these IDs for existing projects and add the eighth profile using a new stable ID (proposed: `motion_design`). User-facing labels may use the new AI-prefixed names without changing stored IDs.

Before changing `configs/creative_profiles.yaml`, inspect profile loading, validation, project serialization and tests. Add migration/alias tests so old projects continue to open unchanged. Do not rename existing IDs as a cosmetic cleanup.

## 5. START-to-finish autonomous workflow

1. **Preflight and safe inventory:** resolve approved source roots, enumerate files read-only, identify duplicates/unsupported media, verify readability and prepare an isolated job workspace.
2. **Media analysis:** inspect containers, streams, timebases, metadata, audio channels, duration and representative frames. Do not modify source media.
3. **Scene intelligence:** detect shot boundaries and classify content; attach confidence and evidence. Missing events remain missing, not synthesized as factual footage.
4. **Synchronization:** group camera recordings, estimate offsets, verify shared events and estimate drift. Preserve per-segment confidence and unresolved regions.
5. **Creative plan:** selected profile turns analysis into a structured, versioned plan. Explain major decisions in a concise edit-decision report.
6. **Automatic editing:** create an editable multi-track timeline using rational frame/sample timebases and explicit source references.
7. **Audio, text and motion:** add profile-required music/speech handling, captions, titles, graphics and optional generated assets as separate editable tracks/assets.
8. **Quality inspection:** validate source references, timeline continuity, sync, media availability, audio peaks/loudness, titles/safe areas, output settings and supported effect mappings.
9. **Repair and recovery:** automatically repair only deterministic, reversible issues; otherwise flag for review. Persist checkpoints and resume without duplicating or corrupting output.
10. **Delivery:** create the native editable project/EDL and a render-ready package. Premiere import requires visible user confirmation. Rendering is performed only on an approved capable machine and output location.

## 6. Seven implementation phases

### Phase 1 — AI Core and orchestration

**Goal:** establish the stable shared control plane before adding more intelligence.

Work:
- Inventory existing project/job, safe I/O, media index, analysis plan, EDL/timeline, render and bridge modules.
- Define versioned contracts: `MediaManifest`, `SceneIndex`, `SyncMap`, `CreativePlan`, `EditDecisionList`, `QCReport`, `JobCheckpoint`.
- Add an orchestrator/state machine with explicit stages, progress, cancellation, idempotency and checkpoint boundaries.
- Add capability-based module registry and profile dependency resolution.
- Keep local-first boundary and source immutability enforced by API design.

Acceptance gate:
- Synthetic job moves through all declared states and can resume after a simulated interruption.
- Unknown profile/module/schema versions fail safely with a useful error.
- No source write/delete/move/rename API is exposed to the pipeline.
- Existing projects and current workflows remain compatible.

### Phase 2 — AI Media Analyzer and Scene Intelligence

**Goal:** make media understandable before creative decisions are made.

Work:
- Strengthen read-only media inventory and stream metadata.
- Add robust shot/scene segmentation and representative-frame extraction in a cache separate from source media.
- Add replaceable adapters for visual classification, people/object/action cues and semantic search.
- Combine heuristic quality metrics with model confidence; do not treat existing sharpness/exposure/contrast scores as semantic understanding.
- Store evidence, timestamps, model/version and confidence for each classification.

Acceptance gate:
- Synthetic benchmark covers cuts, long takes, mixed FPS, variable frame rate, missing/corrupt streams and low-light/blur cases.
- Results are deterministic where deterministic algorithms are used and versioned where model outputs may vary.
- Source hashes remain unchanged.
- Uncertain classifications are flagged rather than silently accepted.

### Phase 3 — AI Synchronization

**Goal:** reliable multi-camera synchronization for all profiles that need it.

Work:
- Camera grouping from timestamps, audio fingerprints/waveforms and shared sound events.
- Estimate coarse offset, fine offset and time drift; optionally use visual anchors when audio is absent or unreliable.
- Support 2–4 cameras initially, with a design that can scale beyond four.
- Produce a piecewise sync map when continuous drift correction is not justified.
- Attach confidence, method, reference camera and unresolved ranges.
- Keep sync analysis independent from Premiere; export verified sync metadata and linked clips to the timeline.

Acceptance gate:
- Synthetic multi-camera tests cover offsets, independent camera audio, shared recorder audio, silence, noise, different sample rates, frame rates, dropped frames and drift.
- Measure offset error and drift error against known synthetic ground truth.
- Low-confidence sections remain uncorrected and are reported.
- Original media hashes are unchanged.
- Do not claim full automatic sync until benchmark thresholds are met.

### Phase 4 — AI Creative Director and Editing Engine

**Goal:** turn understanding into a coherent, editable story.

Work:
- Define profile-specific creative-plan schemas and shot-selection policies.
- Prioritize story coverage, shot variety, continuity, subject priority, pacing and audio/speech constraints.
- Generate an explainable edit decision list with source in/out, track, order, transition intent and reason/confidence.
- Improve multi-track timeline generation and map only effects supported by the active exporter/renderer.
- Preserve user edits and provide regeneration scopes so a small change does not rebuild the whole project.

Acceptance gate:
- Synthetic reference edits test shot selection, chronology, pacing, track roles, continuity and deterministic timeline validity.
- Compare AI choices with reference edit decisions using precision/recall/F1, order similarity and cut-timing metrics.
- No unsupported effect is silently dropped; unsupported mappings fail closed or are clearly substituted with user approval.
- Result is editable and round-trips through the supported project format.

### Phase 5 — Audio, Text and Motion Engines

**Goal:** complete the supporting creative layers.

Work:
- Audio: speech/music separation or classification where justified, beat/downbeat and speech-pause cues, dialogue/music balance, loudness and peak QC.
- Text: Uzbek, Russian and English ASR, speaker/time alignment, editable subtitles, title/credit templates and safe-area checks.
- Motion: text/shape animation, keyframes, reusable motion templates, overlays and profile-driven graphic packages.
- Add optional generative media adapters only behind explicit provenance labels, consent/identity safeguards and separate output paths.
- Keep all audio/text/motion elements editable in the timeline.

Acceptance gate:
- Synthetic speech, music, multilingual caption, beat, title, keyframe and overlay tests.
- Subtitle timing and text editability verified.
- Audio loudness/true-peak measurements validated against configured delivery targets.
- Motion assets render consistently at supported frame rates and dimensions.
- Generated assets are distinguishable from recorded event footage.

### Phase 6 — Quality Inspector and Recovery

**Goal:** prevent silent failures and make long jobs recoverable.

Work:
- Preflight and postflight validation for missing media, offline paths, invalid durations, gaps, overlaps, sync confidence, audio clipping, subtitle overflow, frame-rate mismatch and unsupported effects.
- Safe deterministic repair proposals with before/after reports.
- Atomic output staging, immutable completed outputs, job checkpoints and idempotent resume.
- Structured diagnostics suitable for users and developers; redact private paths/media content from telemetry.
- Keep recovery separate from original media and never clean up user-owned source folders.

Acceptance gate:
- Fault-injection tests cover process termination, disk-full, missing media, corrupt generated artifact, duplicate retry and interrupted export.
- Resume does not duplicate clips, overwrite completed user files or mutate sources.
- Every failed job reports its last safe checkpoint and actionable reason.
- QC blocks delivery when required integrity or structural checks fail.

### Phase 7 — Integrate and validate all eight profiles

**Goal:** connect the profile strategies to the shared core and prove end-to-end behavior.

Work:
- Bring all eight profiles into the versioned profile catalogue, including `motion_design`.
- Preserve legacy profile IDs and existing project compatibility.
- Define per-profile required/optional modules, story rules, track templates, output formats, pacing ranges, quality policies and QC rules.
- Connect the orchestrator to the existing Premiere Bridge only after timeline/export contracts are verified.
- Build a synthetic end-to-end fixture for each profile; use a shared test harness.
- Perform human review on approved reference edits before setting production-quality thresholds.

Acceptance gate:
- Eight profile tests pass through the same shared orchestrator without profile leakage.
- Each profile activates only its declared specialized modules.
- Each profile produces an editable timeline and a truthful QC report.
- Legacy projects open and remain editable.
- Premiere import remains user-confirmed and does not silently alter an open project.
- Source integrity passes before and after each test.
- Real-media, main-workstation render or unsaved Premiere-project tests require separate explicit approval.

## 7. Existing foundations to reuse (not overstate)

The repository already documents and/or contains foundations for:
- Media indexing, scene detection, audio analysis and heuristic visual quality scoring.
- Creative profile configuration and profile-selected analysis plans.
- Multi-track timeline/EDL structures, timeline evaluation and FCP7 XML serialization.
- Pinned FFmpeg/FFprobe, render presets, render planning and synthetic render validation.
- Authenticated loopback Premiere bridge and confirmed synthetic XML import workflow.
- Source-safe I/O, project protection, signed licensing and update primitives.

These foundations do **not** mean the product already has full semantic AI editing, reliable automatic camera sync, beat-aware cutting, speech-aware creative editing, full motion design generation, professional color grading, complete Premiere timeline control or unattended final rendering. Each capability must be implemented and independently verified.

## 8. OpenCode and engineering workflow

Use OpenCode as a coding/repository agent alongside product architecture review and validation. Divide work into small, reviewable tasks:
1. Read current contracts and relevant code before proposing edits.
2. Report exact files, dependencies, risks and tests before changing code.
3. Work on one phase/task at a time; do not let multiple agents edit the same files concurrently.
4. Require explicit task scope and a list of files allowed to change.
5. Use synthetic fixtures and temporary output directories only.
6. Run targeted tests, then relevant broader tests, Ruff/format and Mypy where configured.
7. Review the diff/file hashes and write an evidence report before accepting a task.
8. Never use automatic approval for destructive or broad filesystem operations.
9. Do not alter source media, backups, `VERSION.lock`, pinned FFmpeg binaries, user projects or active Premiere sessions.
10. Keep the main workstation available for real editing; use the designated test machine for safe, lightweight synthetic tests only. Do not run heavy rendering on the test machine.

OpenCode is an implementation assistant, not an authority to change product requirements, security boundaries or user-owned data.

## 9. Immediate next actions

1. Baseline the repository and identify the current state of the AI Core-related modules without changing code.
2. Read existing contracts and tests for media inventory, profiles, synchronization, timeline, evaluation, renderer and Premiere bridge.
3. Produce a module dependency map showing implemented, partial, planned and blocked capabilities.
4. Design and review the Phase 1 contracts and orchestrator state machine.
5. Only after the design is approved, implement Phase 1 in an isolated, additive change set and verify it with synthetic tests.
6. Update the profile catalogue to eight profiles only as a separately tested, backwards-compatible task; do not rename legacy IDs.
7. Maintain a phase evidence report with tests, limitations, source-integrity checks and remaining gaps.

## 10. Current decision record

- **Approved product direction:** one universal application, one shared AI Core, eight creative profiles, autonomous START workflow, editable output.
- **Approved implementation order:** the seven phases in Section 6.
- **Approved AI Sync direction:** shared cross-profile module; combine audio, timestamps and visual anchors; expose confidence and drift handling.
- **Premiere role:** downstream NLE integration and optional rendering, not the AI brain.
- **Safety priority:** original media and user projects remain untouched.
- **Implementation status:** this document records the plan only. It does not claim any new code or feature has been implemented.


## 11. Approved architecture decision — Premiere-led local rendering

**Decision status:** Approved by the user on 2026-11-15. This is an architecture decision, not a claim of implementation.

- **Premiere Pro is the downstream NLE and review surface.** The AI Editor creates the edit plan and editable timeline, then sends it through the Premiere Bridge. The user can inspect and manually refine the timeline in Premiere.
- **Premiere Pro / Adobe Media Encoder is the primary final-export path for Premiere projects.** The AI Editor should coordinate export, queue/status and post-export validation through supported integration mechanisms. The user retains control over delivery settings and project state.
- **Local FFmpeg is a complementary renderer** for supported standalone/automated jobs, not a replacement for the editable Premiere workflow.
- **Customer workstation is the default render node.** Use the customer's available CPU, GPU, VRAM, RAM, hardware encoders and disk capacity. A central high-performance render server is not a launch requirement.
- **Adaptive Render Intelligence** must inspect machine capabilities and the selected creative profile, then choose a validated execution strategy. It must not silently lower final quality; insufficient hardware or unsupported effects/settings must be surfaced clearly.
- **Profile-aware installation:** download or install only the model/asset packages required by the selected profile and enabled features, rather than distributing every heavy model to every customer.
- **Optional cloud AI, not mandatory cloud rendering:** heavy inference/generation may use a local model or an explicitly enabled cloud provider. Original media and private project data must never be uploaded without explicit permission.
- **Backend distinction:** account, licensing, update and optional cloud-service infrastructure may eventually need a modest backend. This is distinct from a central render farm and must not be required for local editing/rendering.
- **Protection:** original media is immutable; all outputs are isolated; output QC and source-integrity checks are mandatory. No Premiere restart, project close/save, or unsaved-session modification without separate approval.

### Planned implementation sequence

1. Define versioned render capability and job contracts, plus engine adapters for Premiere/Media Encoder and FFmpeg.
2. Implement a read-only hardware/software capability probe and profile-to-capability requirements map.
3. Add a Render Manager for preflight, queue/status, progress, safe cancellation, recovery and output QC.
4. Validate Bridge-to-Premiere timeline import and user-confirmed export orchestration using synthetic media.
5. Add adaptive hardware/software selection and explicit preview/proxy choices; verify final-quality settings are preserved.
6. Add optional cloud inference only after provider, privacy, cost and consent controls are reviewed.

Do not mark these capabilities complete until implementation and acceptance tests prove them.
