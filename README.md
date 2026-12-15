# Studio AI

KARIMOV PRODUCTION

Studio AI is a universal, local-first AI video-production assistant designed to
prepare and coordinate creative workflows with Adobe Premiere Pro.

It is not limited to weddings. Project profiles include weddings, events, commercials, product videos,
social media, automotive, motion design and custom work.

## Safety principles

- Original photos, videos and audio are read-only.
- Source media is never renamed, moved, overwritten or deleted.
- Generated project data and media-analysis outputs go only to the configured
  output root.
- Premiere XML import requires a visible human confirmation in the CEP panel.
- The local Premiere bridge binds only to 127.0.0.1 and requires a session token.
- License and update services exchange metadata and signed manifests only.
  User media and project files are not uploaded.
- Automated tests use synthetic files and temporary folders.

## Current implemented foundation

- Protected project creation and project browsing.
- Eight validated creative profiles with project-specific sequence defaults.
- Media indexing, scene detection, audio analysis and quality scoring foundations.
- EDL and FCP7 XML generation for Premiere import.
- Authenticated loopback Premiere bridge with bounded command/result queues.
- Ed25519 entitlement verification and server-side three-day trial registry.
- Unique account-bound paid activation keys, configurable device seats, device deactivation and subscription revocation.
- Profile-selected analysis plans; social/product profiles can skip camera-audio synchronization when it is not required.
- Signed update-manifest verification and hash-checked package staging.

## Important implementation boundaries

The current media-quality scoring is heuristic. The application does not yet
perform full semantic AI editing, automatic application of multicamera alignment
inside Premiere, complete beat-aware cutting, professional color grading, or
automatic transition rendering. Multicamera analysis now estimates per-file
offsets and prepares an editable timeline handoff; a human-confirmed Premiere
import and real-project validation are still required. The current Premiere
bridge queues an XML import and waits for explicit confirmation; it does not
control every Premiere editing operation.

The CEP panel source has not yet been installed or practically tested inside
Premiere on this computer. All current integration checks are virtual.

The licensing code is a server-side foundation, not a deployed subscription
service. A SQLite registry now creates unique account-bound activation keys,
tracks configurable device seats and supports device deactivation and
subscription revocation. Account login, public API hosting, admin UI,
payment-provider webhooks and production HTTPS deployment are still missing.
Offline work is allowed through signed expiry plus a three-day offline-only
grace for monthly/yearly paid plans. The three-day trial has no grace extension;
server-confirmed online expiry blocks new jobs and exports immediately. Offline
revocation is learned at the next sync. The private signing key stays server-side.

The updater verifies signed manifests and stages verified packages. It does
not install or execute updates. The installation and rollback workflow will
be added only after the application distribution format is approved.

## Real-test preparation

The isolated real-media staging, SHA-256 integrity checks, Windows/Premiere preflight and disposable-project acceptance sequence are documented in [docs/REAL_TEST_READINESS.md](docs/REAL_TEST_READINESS.md). The preparation script does not install software, launch Premiere, or modify source media.

## Development

Requirements: Windows 10/11, Python 3.12, FFmpeg/FFprobe pinned by the project.

Run the desktop UI:
    python -c "from wedding_editor.gui import launch_gui; launch_gui()"

Run the full virtual test suite:
    python -m pytest -q

Run static checks:
    ruff check src tests backend
    mypy --strict src/wedding_editor/licensing backend/licensing src/wedding_editor/updater backend/updates

## Project layout

- src/wedding_editor/: desktop application and local workflow engine.
- src/wedding_editor/licensing/: public-key entitlement verification.
- src/wedding_editor/updater/: signed update verification and safe staging.
- backend/licensing/: server-only entitlement signing and trial registry.
- backend/updates/: server-only update manifest signing.
- premiere-extension/: Premiere Pro CEP panel source.
- configs/creative_profiles.yaml: editable creative profiles.
- tests/: virtual unit and integration tests.
- docs/: architecture and security contracts.


### Multicamera drift safety

Windowed audio-clock drift diagnostics are now part of the per-file synchronization runner. A detected variable offset, unreliable local drift window, or insufficient drift evidence blocks constant-offset timeline-plan generation and requires review. The estimator does not time-stretch media; automatic drift correction and variable-speed Premiere representation remain release gates.


### AI Core checkpoint recovery

```powershell
studio-ai core-run --index "E:\StudioAI_RealTest\Job01\output\media_index.json"
studio-ai core-run --index "E:\StudioAI_RealTest\Job01\output\media_index.json" --resume-checkpoint "E:\StudioAI_Output\ai-core-<job>\checkpoint-0004-<timestamp>-cancelled.json"
```

Every completed AI Core stage writes a separate, immutable checkpoint snapshot inside that job's output folder. Recovery validates the job ID, profile, original media-index SHA-256 and protection-policy ID, rechecks indexed SOURCE paths plus available size/mtime/SHA-256 baselines, then rebuilds completed stage artifacts from the existing output files. Completed stages are skipped. Existing files are never overwritten; if a required recovery artifact is missing or a partial output blocks safe continuation, the run stops for review. Use the same media index and the checkpoint from the same job folder.
