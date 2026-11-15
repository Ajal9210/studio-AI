# Dual-PC Resilient Development and Failover

## Goal
Both workstations keep a complete, independently usable source checkout. The private GitHub repository is the synchronization point, not a runtime dependency. Either computer can continue local coding and testing when the other computer is powered off.

## Repository layout
- `main`: reviewed canonical branch.
- `work/main-<task>`: main-PC feature work.
- `work/abdulloh-<task>`: helper-PC feature work.
- Each task branch has one owner. Never edit the same file on both PCs concurrently.
- Merge only after tests, diff review, and source-protection checks.

## Offline failover
1. Each PC has its own full Git clone and local history.
2. If the main PC shuts down, Abdulloh continues from its local clone and assigned task branch. No main-PC service is required to edit, test, or commit locally.
3. If internet is also unavailable, commits remain safely in the local repository and are pushed later.
4. When main returns, fetch the helper branch, review the diff, run focused tests, then merge. Never force-push or reset a working tree to make histories match.
5. The GitHub remote stores source code and documentation only. It never stores user media or render outputs.

## AI coding availability
- VS Code is the common editor on both computers.
- OpenCode is optional and must pass a real model-response test before being considered available.
- If OpenCode is unavailable or its quota is exhausted, continue with the same task branch, work queue, and local test tools. The editor itself does not supply an AI model.
- AI/provider credentials are configured locally on each machine and are never copied through Git.
- A powered-off computer cannot run its own processes. Failover means the other PC continues independently, not that the offline PC is remotely executing.

## Safe synchronization
Use `tools/dual_pc_sync.ps1`:
- `Status`: show branch, remote, and working tree.
- `Check`: reject tracked local configuration, credentials, backups, media, outputs, and Premiere project files.
- `Fetch`: download remote refs without changing working files.
- `Pull`: fast-forward only, and only when the working tree is clean.
- `Push`: push the current committed branch; never force-push.

No automatic merge, checkout, reset, clean, deletion, or overwrite is performed by the helper script.

## Never synchronize
- `.venv/`, Python caches, local logs, outputs, backups, temp folders
- `configs/local.yaml`, `.env*` (except a safe example), API keys, tokens, credentials
- source folders, user photos/videos/audio, camera originals, generated media
- Premiere `.prproj` files, session/cache files, Media Encoder queues
- local FFmpeg/uv binaries and downloaded installers

## Media and machine safety
- Original photos/videos/audio are read-only and remain on the user's own disks.
- Only code, tests, non-secret configuration examples, and technical documentation enter Git.
- Synthetic fixtures only on Abdulloh. No heavy render or real-media tests there.
- Main PC Premiere/Media Encoder sessions are not restarted, closed, or modified by sync operations.
