# KARIMOV PRODUCTION AI EDITOR | Work Queue

> Historical snapshot: this queue was written on 2026-11-15 and is not the live source of truth. The active repository is Ajal9210/studio-AI, with integration work tracked in PR #30 on work/required-architecture-updates. Do not use the old “remote not created” or old workspace paths below as current connection status. Current release gates are documented in docs/STUDIO_AI_REQUIRED_ARCHITECTURE_UPDATES.md.

Last updated: 2026-11-15

## Canonical project and computers
- Main PC: `D:\Projects\wedding-ai-editor`
- Abdulloh PC: `C:\Users\Abdulloh\Projects\KARIMOV_PRODUCTION_AI_EDITOR\app`
- Main local Git repository initialized. Initial protected snapshot: `35c94b6`.
- Private GitHub remote is not created/connected yet. Proposed repository: `Ajal9210/karimov-production-ai-editor`.
- Do not assume cloud synchronization is active until the remote URL is configured and both machines complete push/fetch verification.

## Completed
- [x] Existing project snapshot on both PCs inspected.
- [x] Main PC Git repository initialized on branch `main`.
- [x] Initial protected snapshot committed: 174 files, 35,577 lines.
- [x] Expanded `.gitignore` to exclude local configuration, secrets, environments, backups, outputs, user media, and Premiere project files.
- [x] Confirmed `configs/local.yaml`, `.venv`, `backups/`, and pinned FFmpeg executable are ignored.
- [x] Initial staged-file secret scan found no GitHub token, API key literal, or private-key block.
- [x] VS Code launch requested on both PCs.

## Immediate blockers
- [ ] Create private GitHub repository `Ajal9210/karimov-production-ai-editor` (the connected GitHub tools do not expose repository-creation).
- [ ] Add `origin` to main PC and push protected main snapshot.
- [ ] Create a clean helper checkout from `origin/main`; preserve the existing helper workspace until its unique render-capability work is safely transferred.
- [ ] Integrate helper render-capability prototype on a dedicated branch and review it on main.
- [ ] Verify VS Code process and workspace on both PCs.
- [ ] Verify coding-agent/model availability independently on each PC. Do not rely on OpenCode until a real model response is confirmed.

## Work ownership
- Main PC: AI Core architecture, orchestrator, integration, review, release.
- Abdulloh PC: isolated modules, render capability strategy, tests, lint/type-check, independent continuation.
- One owner per file at a time. Use separate task branches and handoff notes.
- When main PC is offline, Abdulloh continues from its local clone and local task branch. Push when internet returns. Main PC later fetches and reviews; never overwrite or force-push.

## Handoff requirements
Each task records owner, branch, exact files, pre-change backup/hash, test commands/results, unresolved risks, and integration status. Update the queue only through a reviewed commit.

## Absolute safety rules
Never sync or commit `.venv/`, `configs/local.yaml`, `.env*` (except example), tokens, API keys, credentials, backups, source media, outputs, logs, FFmpeg binaries, or Premiere session/project files. Do not move, rename, overwrite, or delete original media. Abdulloh uses synthetic-only tests and does not render. Never restart or close an unsaved Premiere session.
