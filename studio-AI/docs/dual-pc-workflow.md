# Dual-PC Development Workflow

## Canonical project
- Main PC (source of truth): `D:\Projects\wedding-ai-editor`
- Abdulloh helper workspace: `C:\Users\Abdulloh\Projects\KARIMOV_PRODUCTION_AI_EDITOR\app`
- Product roadmap: `docs/ai-core-roadmap-v1.md`
- Phase 1 design: `docs/ai-core-phase1-design.md`

## Computer roles
- Main PC owns architecture, integration, release decisions, and the canonical project.
- Abdulloh PC is the helper workstation for isolated coding tasks, linting, type checks, and synthetic tests.
- Never run renders or tests against real user media on Abdulloh. Do not disturb Premiere or Media Encoder on the main PC.

## Coordination rules
1. Check `WORK_QUEUE.md` before starting a task.
2. Every task has one owner and a list of files. Do not edit the same file on both PCs at once.
3. Keep changes additive where possible. Do not rewrite existing working modules without a reviewed reason.
4. Before integrating helper changes, create a dated backup, review the diff, run the relevant tests, and verify source hashes.
5. Record changed files, test commands, results, and any unresolved issue in `WORK_QUEUE.md`.
6. Main PC remains canonical. A helper copy is not automatically integrated until reviewed and synced.
7. If OpenCode's model call is unavailable or its usage is exhausted, continue from the same queue and checkpoints. Do not start a duplicate implementation.

## Never synchronize
- `.venv/`, Python caches, temporary test caches
- `configs/local.yaml`, `.env*`, tokens, API keys, credentials
- `source/`, user photos/videos/audio, project media
- `output/`, `logs/`, backups, Premiere project/session files

## Non-negotiable safety
- Original media is read-only. Never move, rename, overwrite, or delete it.
- All generated output stays in a job-specific output folder.
- Synthetic-only tests unless the user explicitly approves real media.
- Back up before code/config changes. Never restart or close an unsaved Premiere session.

## 2026-11-15 helper baseline
- Project source snapshot transferred from the main PC; SHA-256 of the transfer archive matched on both computers.
- Abdulloh workspace has Python 3.12, Node.js 24, Git, bundled FFmpeg and uv.
- Runtime and development Python dependencies installed in the helper workspace's own `.venv`.
- VS Code, Python, Pylance, and Ruff extensions are installed on Abdulloh.
- Helper-only `configs/local.yaml` points to an empty synthetic-source folder and a separate output folder. No user media is configured.
- Doctor checks with explicit local config: all checks OK on both computers.
- `DEV_CHECKS.cmd`: Ruff, compileall, and 123 focused tests passed on Abdulloh.
- This file records the workflow; it does not imply automatic live synchronization.
