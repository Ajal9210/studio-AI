# Studio AI real workstation test plan

Planned start: 2026-11-17
Target: the user's Windows workstation with supported Premiere Pro and Media Encoder installation.
Execution model: user-operated local testing. No remote desktop connection, remote control, or device-online prerequisite is required.
Purpose: provide a repeatable local acceptance procedure for real media, Windows paths, GUI, Premiere handoff and local render behavior. Synthetic/CI checks must be reported separately and must not be assumed to have passed.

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
6. Record the exact Studio AI build/commit being tested. Do not assume any branch is installed or deployed.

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

**Current implementation:** the GUI's AI montage button now calls `build_desktop_pipeline_plan` and `run_desktop_pipeline_job`. It pauses at `WAITING_FOR_USER`, exposes the job workspace, and requires the separate Review approval button before resuming export preparation. A cooperative cancellation button requests a stop at a safe stage boundary. The old `start_auto_montage` method remains as a compatibility path; the 2026-11-14 synthetic GUI E2E report validates that legacy path, not the new AI Core UI flow. Synthetic GUI worker tests have been added; real Windows GUI acceptance remains pending.

1. Create a new test job using one supported profile, initially Social Reels or Wedding Cinematic.
2. Click the AI Core montage button with the small disposable sample set.
3. Confirm the UI reports `WAITING_FOR_USER`, displays the OUTPUT/jobs workspace and enables Review approval.
4. Inspect inventory, shots, sync report, quality report, EDL, Premiere XML, render job report and auto report before approving.
5. Confirm that declining/withholding review approval leaves export preparation unrun. Then explicitly approve and verify safe resume in the same GUI session.
6. Do not close the GUI while a review checkpoint is waiting: the core runner persists checkpoints, but GUI restart/reopen recovery is not yet exposed.
7. Start a second disposable run and test cooperative cancellation at a stage boundary.
8. Keep Premiere import and final render as separate explicit approvals.

AI Core GUI acceptance:
- GUI montage button starts an AI Core job and reaches WAITING_FOR_USER before export preparation.
- Review approval is a separate action; without it, no export preparation runs.
- Resume succeeds only when source files and completed artifacts are unchanged.
- Cancellation stops safely at a stage boundary and leaves source files unchanged.
- Review/resume works in the same GUI session. GUI recovery after closing/restarting at WAITING_FOR_USER remains a known limitation.
- All generated files remain inside the fresh OUTPUT/jobs workspace.
- Source hashes before and after match exactly.
- Record the legacy GUI E2E separately; it does not substitute for this new AI Core UI test.

## 4. Creative Studio profile matrix (metadata smoke test)

Use a disposable clip and create a project for each profile. Verify the selected profile ID, project type, sequence size/FPS, track definitions and shot-pacing metadata. Do not treat transition, color or beat-sync configuration as applied timeline behavior yet.

| Profile ID | Sequence | FPS | Expected metadata |
|---|---:|---:|---|
| `wedding_cinematic` | 1920x1080 (16:9) | 25 | camera sync enabled; dissolve; warm_cinematic; music sync configured |
| `event_documentary` | 1920x1080 (16:9) | 25 | camera sync enabled; cut; natural; speech-pause pacing |
| `commercial_brand` | 1920x1080 (16:9) | 25 | dissolve; brand_clean; beat-cut configuration |
| `product_showcase` | 1920x1080 (16:9) | 30 | cut; studio_clean; beat-cut configuration |
| `social_reels` | 1080x1920 (9:16) | 30 | whip_pan configured; vivid_social; vertical track layout |
| `automotive_dynamic` | 1920x1080 (16:9) | 25 | whip_pan configured; contrast_automotive; dynamic pacing |
| `custom_flexible` | 1920x1080 (16:9) | 25 | manual cut; neutral look; flexible tracks |
| `motion_design` | 1920x1080 (16:9) | 30 | graphic-led profile recognized; title/overlay/voice/music/SFX tracks |

Known limitations to record rather than fail the metadata smoke test:
- Transition effects, color-look application and music beat-sync are still pending timeline implementation.
- Motion Design is a registered project profile, not yet a full keyframe/shape/typography editor.
- Automatic timeline alignment remains disabled.

Acceptance:
- All eight IDs load without fallback to another profile.
- Sequence dimensions and frame rates match the table.
- Track definitions and shot-pacing metadata are recorded correctly.
- Pending transition/color/beat-sync behavior is clearly reported and is not falsely marked PASS.

## 5. Premiere Pro handoff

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

## 6. Render and output QC

1. Generate a short low-resolution test render to OUTPUT.
2. First test the local FFmpeg path. Test Media Encoder separately if supported.
3. Verify output file existence, duration, frame size, frame rate, audio presence and playback.
4. Run the post-render QC and inspect warnings.
5. Cancel one disposable test render and verify cleanup affects only its job workspace.

Acceptance:
- Output is playable and matches the requested preset.
- Failed/cancelled jobs do not corrupt source media or previous outputs.
- All outputs stay inside the approved job workspace or OUTPUT folder.

## 7. Camera synchronization benchmark

1. Use a sample with a visible clap or clear transient at the start and near the end.
2. Compare the sync report's estimated offset with the visible/audio reference.
3. Test at least two cameras and one difficult sample with drift or background noise.
4. Keep automatic timeline alignment disabled until measured offsets meet the agreed tolerance.

Acceptance:
- Record estimated and manually measured offsets.
- Document drift over the clip duration.
- Do not enable automatic alignment on a failed or ambiguous sample.

## 8. Staff Admin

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

## 9. Evidence and sign-off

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


## 10. Local test handoff and reporting

This plan is designed for the user to execute locally. Remote Desktop Commander is optional and is not a prerequisite.

1. Install only a package explicitly supplied for this test round. If no verified installer artifact has been supplied, stop and report "package not provided"; do not install an older build and call it current.
2. Open Studio AI normally. Do not run as Administrator unless a specific test requires it.
3. Run the built-in Diagnostics first and export the JSON report to a fresh folder outside SOURCE.
4. Run the synthetic test sequence before selecting any personal media. Use a newly created disposable SOURCE and OUTPUT pair.
5. For each failed step, capture the exact error text and the exported diagnostic/log files. Redact tokens, passwords, connection strings and personal media paths before sharing.
6. Send the diagnostic JSON and relevant logs back for analysis. Do not send API keys, license secrets, database URLs or original footage.
7. The development team will map each report to a defect, make a source fix, run the available local/CI checks, and issue a new candidate only when a reproducible package can be produced.
8. The user then repeats only the affected acceptance steps plus the required regression checks.

### User report format

- Studio AI version/build:
- Windows version:
- Test ID (for example RT-03):
- Result: PASS / FAIL / BLOCKED
- Exact steps performed:
- Expected result:
- Actual result:
- Error text:
- Diagnostic/log file names:
- Did any original SOURCE file change? YES / NO

Never include credentials or secrets in the report. A screenshot is optional; text and diagnostic files are preferred.
