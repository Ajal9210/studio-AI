# Studio AI Real-Test Report

- Test job ID:
- Date/time (local + timezone):
- Operator:
- Repository branch / commit:
- Windows version:
- PC CPU / RAM / GPU:
- Python version:
- FFmpeg / FFprobe version:
- Premiere Pro version:
- CEP extension version:
- Studio AI build/version:
- Test output root:
- Disposable Premiere project:
- Media manifest path:

## Media sample

| Camera | Original relative file | Staged file | Duration | FPS | Audio | SHA-256 verified |
|---|---|---|---:|---:|---|---|
| CAM_A | | | | | | |
| CAM_B | | | | | | |
| CAM_C | | | | | | |
| CAM_D | | | | | | |

## Test results

Allowed statuses: PASS / FAIL / BLOCKED / NOT RUN.

| ID | Status | Evidence path | Observation / issue |
|---|---|---|---|
| RT-01 Environment preflight | NOT RUN | | |
| RT-02 Media staging + initial hash | NOT RUN | | |
| RT-03 Two-camera baseline | NOT RUN | | |
| RT-04 Split recordings | NOT RUN | | |
| RT-05 Three/four cameras | NOT RUN | | |
| RT-06 Mixed frame rates | NOT RUN | | |
| RT-07 Positive/negative starts | NOT RUN | | |
| RT-08 Weak/silent/insufficient audio | NOT RUN | | |
| RT-09 Timeline handoff/XML validation | NOT RUN | | |
| RT-10 CEP explicit confirmation | NOT RUN | | |
| RT-11 Reconnect recovery | NOT RUN | | |
| RT-12 Result acknowledgement retry | NOT RUN | | |
| RT-13 Premiere save/reopen | NOT RUN | | |
| RT-14 Final source/project integrity | NOT RUN | | |

## Synchronization observations

- Sequence FPS:
- Camera reference:
- Pairwise measured offsets:
- Resolved per-file offsets (seconds):
- Resolved per-file offsets (frames):
- Confidence values:
- Independent reference cue (clap/speech/applause/impact/timecode):
- Independently measured expected offsets by camera:
- Rejected/low-confidence files:
- Mixed-FPS conversion notes:
- Drift observed?:
- Drift correction status: NOT IMPLEMENTED / NOT TESTED

## Timeline / Premiere observations

- Expected clip count:
- Imported clip count:
- Expected camera tracks:
- Actual camera tracks:
- Missing-media warnings:
- Source in/out checks:
- Sequence timebase:
- Manual edits required:
- Premiere import result:
- Save/reopen result:

## Integrity closeout

- Initial source SHA-256 verification:
- Final source SHA-256 verification:
- Original project SHA-256 before:
- Original project SHA-256 after:
- Disposable project SHA-256 before:
- Disposable project SHA-256 after:
- Any original files changed? MUST BE NO.
- Any original Premiere project changed? MUST BE NO.

## Defects and blockers

| ID | Severity | Reproduction steps | Expected | Actual | Evidence |
|---|---|---|---|---|---|
| | | | | | |

## Final disposition

- [ ] PASS: all applicable P0 acceptance tests passed.
- [ ] FAIL: one or more P0 tests failed.
- [ ] BLOCKED: environment or missing implementation prevented execution.
- [ ] NOT READY FOR RELEASE.

Reviewer:
Approval date:
