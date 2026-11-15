# KARIMOV PRODUCTION AI EDITOR | Work Queue

Last baseline sync: 2026-11-15

## Active source of truth
Main PC: `D:\Projects\wedding-ai-editor`

Helper workspace: `C:\Users\Abdulloh\Projects\KARIMOV_PRODUCTION_AI_EDITOR\app`

## Completed setup
- [x] Copy canonical source snapshot to Abdulloh PC.
- [x] Verify transfer archive SHA-256 on both PCs.
- [x] Install helper Python runtime and development dependencies.
- [x] Copy pinned FFmpeg and uv tools; verify binary hashes.
- [x] Install VS Code Python, Pylance, and Ruff extensions on Abdulloh.
- [x] Add matching VS Code workspace settings on both PCs.
- [x] Configure helper-only synthetic source root and isolated output root.
- [x] Run doctor with explicit local config: all checks OK on both PCs.
- [x] Add `DEV_CHECKS.cmd`; helper run passed Ruff, compileall, and 123 tests.

## Pending
- [ ] Verify OpenCode model connectivity on main PC.
- [ ] Verify a trusted VS Code installation on main PC. Current install attempt has not produced a verified `Code.exe`.
- [ ] Establish reviewed Git/patch integration workflow for helper contributions.
- [ ] Implement Phase 1 orchestration additively, following `docs/ai-core-phase1-design.md`.

## Task ownership
- Main PC: architecture, orchestration integration, canonical code review.
- Abdulloh PC: assigned isolated modules, lint/type checks, synthetic-only tests.
- Do not edit the same file on both PCs at the same time.

## Handoff format
For every completed task record:
1. Owner and task name.
2. Exact changed file paths.
3. Backup location and pre-change hash evidence.
4. Test/lint commands and exact results.
5. Remaining risks or blockers.
6. Whether the change has been reviewed and integrated into the main project.

## Safety gate
Never sync `.venv`, `configs/local.yaml`, credentials, source media, outputs, logs, backups, or Premiere session files. Original media remains read-only. No render on Abdulloh.
