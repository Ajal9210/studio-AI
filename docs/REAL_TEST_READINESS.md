# Studio AI 1.1.0 — Real-Test Readiness Pack

Status: preparation only. No real media has been staged or processed by this pack.
Owner: Studio AI integration branch `work/required-architecture-updates`.
Safety rule: the test uses copied media and a new disposable Premiere project. The user's original media and working Premiere projects are never test targets.

## 1. What is prepared

- `tools/real_test_preflight.ps1`: read-only Windows/Studio AI/Premiere/CEP environment preflight.
- The same script has an explicit `Stage` action that copies only user-selected relative media paths into a new test folder, verifies SHA-256 before/after copying, and writes a local manifest.
- The explicit `Verify` action checks both original and staged copies against the manifest and writes an integrity report.
- Test order, acceptance conditions, stop conditions and result evidence are defined below.
- Existing synthetic unit tests remain separate from the later real-media/Premiere acceptance run.

This pack does not install software, edit configuration, alter registry settings, launch/close Premiere, save a Premiere project, or run media analysis automatically.

## 2. Preparation commands

Run from the repository root in Windows PowerShell 5.1 or later.

### 2.1 Read-only environment preflight

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\real_test_preflight.ps1 -Action Preflight
```

Optional explicit Premiere executable path:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\real_test_preflight.ps1 -Action Preflight -PremiereExe "C:\Program Files\Adobe\Adobe Premiere Pro 2023\Adobe Premiere Pro.exe"
```

A BLOCKED result means the relevant dependency or extension must be prepared manually. The script deliberately does not download, install, configure, or restart anything.

### 2.2 Stage a small, explicitly selected sample

Choose representative short clips from each camera, including split-file examples. Do not select the entire wedding folder by default. The destination must be a new folder outside the source tree and outside the repository.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\real_test_preflight.ps1 -Action Stage -SourceRoot "F:\Transfer_Abdulloh" -StageRoot "E:\StudioAI_RealTest\Job01" -MediaFiles @(
  "CAM_A\sample_A_001.mp4",
  "CAM_A\sample_A_002.mp4",
  "CAM_B\sample_B_001.mp4",
  "CAM_B\sample_B_002.mp4"
)
```

Replace the sample relative paths with real, existing filenames. The script refuses a missing file, unsupported extension, duplicate selection, symlink/reparse point, destination inside the source, or an already existing destination folder. It does not overwrite an existing staged folder.

The generated `media-manifest.json` contains original and staged paths, byte sizes and SHA-256 values. It is local test evidence and must not be committed to GitHub because it contains machine-specific paths.

### 2.3 Verify before and after the test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\real_test_preflight.ps1 -Action Verify -ManifestPath "E:\StudioAI_RealTest\Job01\media-manifest.json"
```

Run Verify once immediately after staging and again after the Premiere test. Any FAIL means stop: do not continue, clean up, or overwrite anything. Preserve the evidence and investigate.

## 3. Disposable Premiere project

1. Keep the user's current working project closed or untouched. Do not use it as the import target.
2. Launch Premiere Pro manually only after preflight is ready.
3. Create a brand-new project inside the staged test folder, for example `E:\StudioAI_RealTest\Job01\premiere\StudioAI_RealTest.prproj`.
4. Import only the staged media copy into this disposable project.
5. Save the empty test project once before testing the bridge. Record its SHA-256.
6. Install/copy the CEP panel manually only if it is not already installed. Do not change registry settings automatically.
7. Start the local Studio AI bridge from the app and use its current session token. Never paste the token into logs or the report.
8. Confirm the CEP panel shows the correct local connection. Do not confirm an import until the active project path is the disposable project path.
9. After import, inspect the sequence and save only the disposable project. Reopen it and verify media links and track layout.

The CEP host import call only reports that Premiere accepted the import request. It does not prove that every clip, track, source in/out point or sequence property is correct. The operator must inspect the imported sequence.

## 4. Test sequence and acceptance matrix

| ID | Test | Pass condition | Stop condition |
|---|---|---|---|
| RT-01 | Environment preflight | Python 3.12 project environment, pinned FFmpeg/FFprobe, Premiere 2023 and CEP panel detected | Any required item missing |
| RT-02 | Media staging | Every selected file copied and source/copy SHA-256 matches | Any copy/hash mismatch |
| RT-03 | Two-camera baseline | Both cameras represented; offset direction and sequence positions match the independently recorded reference | Missing/duplicated clip or unexplained offset |
| RT-04 | Split recordings | Every selected split file is represented and mapped to the correct camera | Any selected split file silently omitted |
| RT-05 | Three/four cameras | Every selected camera represented on distinct, reviewable tracks | Camera omitted or wrong track |
| RT-06 | Mixed frame rates | Source FPS and sequence FPS are reported; timeline positions and durations follow the configured rational sequence timebase | Silent FPS coercion or unexplained duration change |
| RT-07 | Negative/positive starts | Negative offsets trim source in-points; positive offsets move record in-points; no negative sequence positions | Incorrect trim or negative timeline placement |
| RT-08 | Weak/silent/insufficient audio | Low-confidence or failed status is explicit; no fabricated alignment or automatic export | Weak match silently accepted |
| RT-09 | Timeline handoff | XML is inside the configured output root, valid, and contains the expected sequence/media references | Path escapes output root or malformed XML |
| RT-10 | CEP confirmation | Panel displays target XML and waits for a human click; import goes only to the disposable project | Import occurs without confirmation or wrong project is active |
| RT-11 | Reconnect recovery | Delivered pending command is restored after panel reconnect; no automatic import | Reconnect triggers an import |
| RT-12 | Result acknowledgement retry | Retry reports the stored result without repeating the Premiere import call | Duplicate import after acknowledgement retry |
| RT-13 | Premiere reopen | Disposable project reopens, expected sequence/tracks remain, and no staged media is offline | Missing media, corrupt project or unexplained sequence changes |
| RT-14 | Integrity closeout | Original and staged SHA-256 values still match manifest; original project hash unchanged | Any original/source hash changes |

### Explicit limitation

Variable audio drift within a single recording is not implemented yet. Current synchronization resolves a constant per-file offset with sub-frame precision. RT-03 through RT-08 must not be interpreted as proof of drift correction. A drifted recording must be marked unsupported/review-required until a dedicated drift-segment implementation and tests exist.

## 5. Run order

1. Read-only preflight.
2. Select and stage the smallest representative media sample.
3. Verify SHA-256.
4. Record the empty disposable Premiere project path and hash.
5. Run the Studio AI ingest/probe/sync workflow only against the staged folder.
6. Review the per-file sync report and confidence values before generating timeline XML.
7. Generate XML only into the job-specific output folder.
8. Import through CEP only after confirming the active disposable project.
9. Inspect timeline, save/reopen the disposable project, and record observations.
10. Run media integrity Verify again.
11. Complete the real-test report template. Mark each test PASS, FAIL, BLOCKED or NOT RUN and attach evidence paths.

## 6. Release gate

Real-test preparation is not a test result. Studio AI 1.1.0 remains unreleased until:
- The complete synthetic CI workflow passes with visible logs.
- RT-01 through RT-14 have evidence and no unresolved P0 failure.
- Variable drift is either implemented and tested or explicitly excluded from the supported feature claims.
- A Windows build/installer is created and validated.
- The PR is reviewed and intentionally approved for merge. No automatic merge or release is permitted.

## 7. Evidence retention

Keep the following under the job-specific test folder, not in the repository:
- `media-manifest.json`
- `media-integrity-verification.json`
- preflight output text
- Studio AI sync report and confidence diagnostics
- generated Timeline V3/EDL/XML
- disposable `.prproj` and its before/after SHA-256
- screenshots of Premiere sequence settings, track layout and any warnings
- completed real-test report

Never store bridge tokens, API keys, license secrets, personal card details or unrelated source media in the evidence pack.
