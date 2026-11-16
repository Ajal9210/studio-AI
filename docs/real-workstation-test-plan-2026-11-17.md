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

**Known integration blocker before the workstation session:** the current GUI START button still calls the legacy `run_auto_pipeline` directly. The AI Core desktop adapter exists separately, but GUI START has not yet been wired to it. The 2026-11-14 synthetic GUI E2E report validates the legacy GUI-to-render path only. Do not mark GUI-to-AI-Core integration as PASS until a dedicated adapter integration test and UI handoff are implemented.

1. Create a new test job using one supported profile, initially Social Reels or Wedding Cinematic.
2. Run the existing GUI START path with the small disposable sample set. Record it explicitly as **legacy pipeline** behavior.
3. Confirm the legacy path writes all generated artifacts to a fresh OUTPUT directory and preserves source hashes.
4. Inspect inventory, shots, sync report, quality report, EDL, Premiere XML, render job report and auto report.
5. Keep Premiere import and final render as separate explicit approvals.
6. Separately verify the AI Core runner's synthetic checkpoint/resume/cancellation tests in CI. The GUI-level AI Core acceptance remains BLOCKED until the UI is wired to `build_desktop_pipeline_plan` / `run_desktop_pipeline_job` and a dedicated integration test passes.

Legacy GUI path acceptance:
- Analysis completes using the disposable sample set.
- All generated files remain inside the fresh OUTPUT job folder.
- Source hashes before and after match exactly.

AI Core GUI acceptance (**BLOCKED until START integration is implemented**):
- Job reaches WAITING_FOR_USER before export preparation.
- No approval means no export preparation.
- Resume succeeds only when source files and completed artifacts are unchanged.
- Cancellation stops safely at a stage boundary.
- Source hashes before and after match exactly.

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
