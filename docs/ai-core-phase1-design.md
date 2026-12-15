# AI Core Phase 1 — Technical Design

Status: Design baseline; implementation pending review
Date: 2026-11-15
Parent plan: `docs/ai-core-roadmap-v1.md`

## Objective

Introduce a small, testable orchestration layer that coordinates existing analysis and editing components without rewriting them. Phase 1 does not add semantic AI, new synchronization algorithms, model providers, motion graphics or unattended rendering. It establishes the shared job lifecycle and stable contracts that later phases will use.

## Existing foundations verified by source inspection

- `src/wedding_editor/automation.py::run_auto_pipeline`: current one-command pipeline. It reads a validated media index, optionally runs audio sync, runs scene detection, scores shots, builds an EDL and exports Premiere XML plus a render-job manifest. It deliberately does not launch/control Premiere.
- `src/wedding_editor/core/models.py`: frozen Pydantic models for media, shots, sync results, timeline items and canonical EDL. Timeline time is represented in integer frames.
- `src/wedding_editor/core/creative_profiles.py`: validated profile catalogue, profile lookup and concrete timeline templates.
- `src/wedding_editor/core/policy.py`: explicit SOURCE / OUTPUT / TOOLS path roles; SOURCE is never writable.
- `src/wedding_editor/core/safe_io.py::SafeWriter`: writes only under one output root, rejects traversal and overwrite by default, and deliberately has no working delete/move/rename operations.
- `src/wedding_editor/core/manifest.py::ManifestSession`: source SHA-256 baseline, checkpoints and final integrity evidence.
- `src/wedding_editor/core/ingest.py::build_media_index`: media inventory/index.
- `src/wedding_editor/analysis/runner.py::run_scene_detection`: read-only source analysis and output-only shot artifacts.
- `src/wedding_editor/analysis/sync_runner.py::run_audio_sync`: audio extraction and pairwise offset estimation; report explicitly sets `automatic_timeline_alignment: false`.
- `src/wedding_editor/analysis/edit_decisions.py::build_edit_decisions`: deterministic first-pass shot selection, not semantic creative editing.
- `src/wedding_editor/analysis/edl_builder.py::build_edl`: pure EDL builder.
- Existing relevant tests: `test_automation.py`, `test_creative_profiles.py`, `test_manifest.py`, `test_safe_io.py`, `test_policy.py`, `test_models.py`, `test_premiere_bridge.py`.

## Architectural decision

Add a new package `src/wedding_editor/orchestration/` (proposed) as the AI Core job coordinator. Keep `core/`, `analysis/`, `render/` and `premiere_bridge.py` as reusable domain/adapter layers. Do not rename the existing application package during this phase.

The orchestrator owns:
- job creation and validated profile resolution;
- dependency ordering and module registration;
- explicit job state transitions;
- progress, structured warnings and stage results;
- checkpoint/recovery metadata;
- enforcement of the existing protection policy at module boundaries.

The orchestrator does not own:
- decoding/analysis algorithms;
- creative profile-specific story rules;
- rendering implementation;
- direct Premiere UI automation;
- unrestricted filesystem access or arbitrary network access.

## Proposed contracts

All contracts are versioned and validated. Prefer frozen Pydantic models and stable string IDs.

### JobRequest

- `schema_version`
- `job_id` (generated UUID)
- `source_root` (must resolve to PathRole.SOURCE)
- `output_root` (must resolve to PathRole.OUTPUT)
- `profile_id` (must exist in the current catalogue)
- `sequence_name` (optional)
- `options` (strictly validated profile/module options; no arbitrary executable values)

### JobState

Proposed states:
`created`, `preflight`, `ingesting`, `analyzing`, `synchronizing`, `planning`, `editing`, `enriching`, `quality_check`, `ready_for_review`, `export_preparation`, `completed`, `waiting_for_user`, `cancelled`, `failed`, `recovering`.

Transitions must be explicit and validated. Terminal states are `completed`, `cancelled` and `failed`. `waiting_for_user` is resumable and must record the question/reason. A failed optional module may be recorded as a warning only if the profile declares it optional; a failed required module blocks delivery.

### StageResult

- `schema_version`
- `module_id`
- `status`: `completed`, `skipped`, `warning`, `failed`
- `input_refs` and `output_refs` (relative paths within the job workspace, never arbitrary absolute paths)
- `warnings`
- `confidence` (optional normalized 0..1; never fabricated)
- `started_at`, `finished_at`
- `implementation_version`

### JobCheckpoint

- `schema_version`
- `job_id`, `profile_id`, `job_state`
- `completed_stage_ids`
- `stage_results`
- `source_manifest_digest`
- `protection_policy_id`
- `created_at`, `updated_at`

A resume must revalidate the source manifest and every claimed output artifact before skipping completed stages. If the source manifest differs, stop and require a new run. Never resume by overwriting an existing output. Resume into the same uniquely claimed job workspace only when the checkpoint and output ownership are verified.

### Module contract

Each registered module declares:
- stable `module_id` and implementation version;
- required/optional status for the selected profile;
- dependencies (other module IDs);
- input/output schema versions;
- a deterministic or model-backed execution classification.

Execution receives a constrained `JobContext` containing the validated profile, config, `ProtectionPolicy`, `SafeWriter`, source manifest session, job workspace and cancellation signal. It returns a `StageResult`. Modules must not receive unrestricted write access to source paths.

## First adapters (no algorithm rewrite)

The initial registry may wrap existing functions:
- media inventory -> `build_media_index`;
- scene detection -> `run_scene_detection`;
- camera audio analysis -> `run_audio_sync`;
- first-pass quality/selection -> existing quality scoring and `build_edit_decisions`;
- timeline assembly -> `build_edl`;
- Premiere package export -> current XML exporter.

The current `run_auto_pipeline` remains the compatibility path until the new orchestrator proves equivalent behavior in synthetic tests. Do not delete or replace it in Phase 1.

## Safety and privacy invariants

1. All source paths must be inside approved SOURCE roots and are read-only.
2. Every generated artifact is written through `SafeWriter` into a fresh OUTPUT job directory.
3. No overwrite, delete, rename or move of source/user-owned files.
4. Start and finish source SHA-256 manifests; checkpoint before and after high-risk stages.
5. Model adapters receive only the minimum approved data. No upload/network provider is enabled by Phase 1.
6. A job may not invoke Premiere or render automatically in Phase 1.
7. No automatic installation, updater action, registry change or CEP modification.
8. Do not modify or restart active Premiere sessions.

## Phase 1 implementation tasks

1. Add the orchestration package and typed contracts.
2. Add the explicit state-transition validator.
3. Add a module registry and deterministic dependency resolver.
4. Add a sequential orchestrator that supports progress callbacks, cancellation, structured stage results and checkpoints.
5. Add adapters for existing functions only after their input/output boundaries are explicit.
6. Keep the existing GUI and `run_auto_pipeline` untouched until an integration design is separately reviewed.

## Required tests

- Valid and invalid job-state transitions.
- Unknown profile and malformed request rejection.
- Module dependency order, missing dependency and cycle rejection.
- Required module failure blocks; optional module failure is recorded as warning.
- Checkpoint serialization round-trip and schema-version rejection.
- Resume refuses changed source hashes and missing/corrupt output artifacts.
- Duplicate resume does not duplicate completed artifacts.
- All source file hashes and metadata remain unchanged across a synthetic orchestration run.
- Writes outside a fresh OUTPUT workspace are rejected.
- Existing automation/profile/manifest/safe-I/O/timeline tests remain green.

## Acceptance gate

Phase 1 is complete only when the new orchestrator runs a synthetic job end-to-end through registered adapters, emits a valid editable EDL/package, records a recoverable checkpoint, and proves source integrity before/after. Existing automation remains functional. No claims of semantic AI or full auto-sync are made.

## Repository cautions

- The project root currently has no `.git` directory, so normal Git diff/rollback is unavailable. Before any code modification, create and verify a separate timestamped backup of each file to be changed, or use a new additive file only.
- Historical baseline (2026-11-15): the profile config and tests then expected seven profiles. The eight-profile catalogue migration is now implemented on the Studio AI integration branch; stable legacy profile IDs are preserved. See configs/creative_profiles.yaml and docs/STUDIO_AI_REQUIRED_ARCHITECTURE_UPDATES.md for current status.
- The main workstation is also the user's editing computer. Avoid long-running tests, render jobs, application restarts and heavy media analysis during active editing.


## Approved architecture decision — Premiere-led local rendering (2026-11-15)

Status: Product/architecture decision approved; implementation not yet implied.

### Decision

KARIMOV PRODUCTION AI EDITOR remains the central user-facing control plane and AI orchestration layer. Adobe Premiere Pro is the downstream non-linear editor (NLE): it receives the verified editable timeline through the Premiere Bridge, displays the edit for review, and remains the professional environment in which the user can make manual changes. Final export for Premiere projects is performed through Premiere Pro / Adobe Media Encoder, coordinated from the AI Editor where the supported integration permits it.

A local FFmpeg renderer remains an additional execution path for supported standalone or automated renders. It is not a replacement for Premiere and must not silently flatten or substitute for the editable Premiere project.

### Local-first compute and adaptive workload

- Default rendering location is the customer's own workstation. Use its available CPU, GPU hardware encoders, VRAM, RAM and disk capacity; do not require every customer to upload media to a central render server.
- Add an Adaptive Render Intelligence capability-detection and scheduling layer. Before a job, inspect available hardware/software capabilities and compare them with the selected creative profile, sequence settings, effects and delivery requirements.
- The selected profile determines required modules and workload. The machine capability determines a supported execution strategy. Neither may silently reduce the requested output quality; unsupported settings or insufficient resources must be reported with clear choices.
- Prefer hardware acceleration when it is supported and validated; provide a compatible software fallback where feasible. Use proxy/preview modes as explicit, reversible workflow settings, not as an undisclosed change to final export quality.
- Download/install only the model and asset packages required by the chosen profile and enabled features. Do not make every customer install every model family.
- Heavy AI inference/generation may use an optional local model or an explicitly enabled cloud provider. No original media or private project data may be uploaded without explicit user permission and a documented provider/privacy policy.
- A central high-performance render server is not a launch prerequisite. A small backend may later support accounts, licensing, updates, job metadata or opt-in cloud features; these services are separate from media rendering and must not become a hidden dependency for local editing/export.

### Render orchestration responsibilities

The AI Editor's Render Manager is responsible for capability preflight, render-engine selection, job creation, progress/status, cancellation where supported, structured error reporting, retry/recovery, output isolation and post-render QC. It coordinates Premiere/Media Encoder through supported Bridge/integration mechanisms and invokes local FFmpeg only for explicitly supported job types.

Premiere import remains a visible user-confirmed action. Export must also respect the user's project state and explicit delivery choices. Never restart Premiere, close/save an active project, or alter an unsaved session without separate user approval.

### Safety and acceptance requirements

- Source media remains read-only and immutable. All generated/rendered outputs go to a fresh, isolated output directory; never overwrite source media or an existing user deliverable by default.
- Record source integrity evidence and validate output existence, decodability, duration, frame size/rate, audio streams and expected render settings before declaring success.
- Report the actual engine and hardware/software path used. Do not claim GPU acceleration unless verified.
- Test with synthetic media first. Real-media rendering, active Premiere session operations and disruptive integration tests require separate explicit approval.
- Validate supported Premiere/Media Encoder control on the installed versions; do not assume every export action is controllable through the current Bridge.
- If a workstation cannot satisfy a profile's requirements, explain the limitation and offer supported local settings or explicitly opted-in cloud processing. Do not silently offload private media.

This decision defines the target architecture. It does not claim that Adaptive Render Intelligence, full Media Encoder control, cloud inference or all render fallbacks are already implemented.
