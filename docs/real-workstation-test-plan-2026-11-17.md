# Studio AI real workstation test plan

Planned start: 2026-11-17
Target: the user's Windows workstation with the supported Premiere Pro and Media Encoder installation.
Purpose: validate real media, Windows paths, GUI, Premiere handoff and local render behavior after synthetic CI passed.

## Safety rules

- Use a dedicated test source folder and a separate output folder.
- Start with copies of a small approved sample set. Never use the only copy of valuable footage.
- Studio AI must read original source media only. Do not allow delete, move, rename, overwrite or upload operations.
- Do not open or modify an existing unsaved Premiere project. Use a new blank test project.
- Keep paid AI providers disabled. Do not enter provider keys or trigger paid calls during this test.
- Do not run payment, subscription, production deployment or auto-update actions.
- Stop immediately if a test attempts to write inside the source folder or outside the approved output folder.

## 1. Environment and integrity

1. Record Windows version, Python version, Premiere Pro version and Media Encoder version.
2. Confirm FFmpeg/FFprobe versions and the pinned executable hashes.
3. Run the desktop diagnostic and protection-policy status commands.
4. Confirm the selected SOURCE and OUTPUT roots do not overlap.
5. Record SHA-256 hashes for the sample source files before testing.
6. Confirm the Staff Admin branch and full-system branch are still Draft and not deployed.

Acceptance:
- Diagnostics complete without missing required tools.
- Pinned FFmpeg/FFprobe verification passes.
- SOURCE and OUTPUT boundaries are explicit and disjoint.

## 2. Small media ingest

1. Use 3-5 short sample clips, ideally including one camera with audio and one separate audio file.
2. Build the media index into the approved OUTPUT folder.
3. Inspect the index for correct relative paths, duration, frame rate, dimensions and audio stream metadata.
4. Confirm no source file timestamp, path or hash changed.

Acceptance:
- Every indexed path resolves inside SOURCE.
- Missing, traversal and Windows-rooted paths are rejected.
- No generated file appears in SOURCE.

## 3. Desktop analysis and AI Core adapter

1. Create a new test job using one supported profile, initially Social Reels or Wedding Cinematic.
2. Run the desktop pipeline through AI Core.
3. Confirm the job creates its own workspace under OUTPUT/jobs.
4. Inspect inventory preflight, shots, sync report, quality report, EDL, Premiere XML and auto report.
5. Stop at the review gate. Confirm export preparation has not run.
6. Resume only after explicitly approving the review checkpoint.
7. Confirm the resumed job does not rerun completed stages and validates source hashes and existing artifacts first.

Acceptance:
- Job reaches WAITING_FOR_USER before export preparation.
- No approval means no export preparation.
- Resume succeeds only when source files and completed artifacts are unchanged.
- Source hashes before and after match exactly.

## 4. Premiere Pro handoff

1. Open a new blank Premiere project.
2. Run Bridge preflight on the generated package.
3. Review the sequence name, frame size, frame rate, track mapping, clip order and media paths.
4. Explicitly confirm import only after the preview is correct.
5. Verify the imported sequence and media links in Premiere.
6. Do not save over any existing project. Save only to the approved OUTPUT test folder.

Acceptance:
- No missing media.
- Correct sequence settings and expected clip/track order.
- Existing projects and source files remain untouched.
- Bridge never saves, closes, restarts or modifies an active unsaved project without explicit confirmation.

## 5. Render and output QC

1. Generate a short low-resolution test render to OUTPUT.
2. First test the local FFmpeg path. Test Media Encoder separately if supported.
3. Verify output file existence, duration, frame size, frame rate, audio presence and playback.
4. Run the post-render QC and inspect warnings.
5. Cancel one disposable test render and verify cleanup affects only its job workspace.

Acceptance:
- Output is playable and matches the requested preset.
- Failed/cancelled jobs do not corrupt source media or previous outputs.
- All outputs stay inside the approved job workspace or OUTPUT folder.

## 6. Camera synchronization benchmark

1. Use a sample with a visible clap or clear transient at the start and near the end.
2. Compare the sync report's estimated offset with the visible/audio reference.
3. Test at least two cameras and one difficult sample with drift or background noise.
4. Keep automatic timeline alignment disabled until measured offsets meet the agreed tolerance.

Acceptance:
- Record estimated and manually measured offsets.
- Document drift over the clip duration.
- Do not enable automatic alignment on a failed or ambiguous sample.

## 7. Staff Admin

1. Use a dedicated verified test account whose role is provisioned as `staff` by an authorized database operator.
2. Sign in to the Staff Admin page.
3. Verify overview, users, devices, tasks, subscriptions and audit panels.
4. Create a test support conversation from a normal user account.
5. Reply and change its status from Staff Admin.
6. Confirm the actions appear in the audit log.
7. Confirm a normal user and an unverified staff account receive HTTP 403 for staff inventory endpoints.

Acceptance:
- Staff can view operational inventory and handle support.
- Staff cannot assign roles, delete accounts, change billing, access secrets, view local media paths or control Premiere.
- All support reads and actions are audit-recorded.

## 8. Evidence and sign-off

Record:
- Windows/Premiere/Media Encoder/FFmpeg versions.
- Test source file hashes before and after.
- Job ID and profile.
- AI Core checkpoint and resume result.
- Premiere import result and any missing-media warnings.
- Render output properties and QC report.
- Camera sync measured offsets and drift.
- Staff access-denial and audit-log results.
- Screenshots/logs for every failed or ambiguous step.

Do not mark Phase 1 complete until every required acceptance item is either PASS or explicitly recorded as a known limitation with an owner and follow-up action.
