# Studio AI 1.1.0 — Real-Test Readiness Pack

Status: preparation only. No real media has been staged or processed by this pack.
Owner: Studio AI integration branch `work/required-architecture-updates`.
Safety rule: the test uses copied media and a new disposable Premiere project. The user's original media and working Premiere projects are never test targets.

## 1. What is prepared

- `tools/real_test_preflight.ps1`: read-only Windows/Studio AI/Premiere/CEP environment preflight.
- Its explicit `Stage` action copies only user-selected relative media paths into a new test folder with separate `source`, `output` and `evidence` roots. It verifies SHA-256 before/after copying, optionally records the original working Premiere project's baseline SHA-256, and writes a local manifest.
- Its explicit `Verify` action checks both original and staged media copies plus the protected original Premiere project against their baselines.
- `tools/build_real_test_inventory.ps1`: probes only the staged copies using the pinned FFprobe binary after checking its size and SHA-256 against `tools/ffmpeg/VERSION.lock`. It writes the exact read-only inventory schema expected by Studio AI's ingest command.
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
) -ProtectedProject "D:\Projects\wedding-ai-editor\path\to\working-project.prproj"
```

Replace the sample relative paths and protected project path with real, existing paths. Omit `-ProtectedProject` only if there is no saved original project to baseline. The script refuses a missing file, unsupported extension, duplicate selection, symlink/reparse point, destination inside the source, or an already existing destination folder. It does not overwrite an existing staged folder.

The generated `media-manifest.json` contains original and staged paths, byte sizes and SHA-256 values. It is local test evidence and must not be committed to GitHub because it contains machine-specific paths.


### Sample selection rules

For the first real run, select a deliberately small sample rather than an entire event:
- Start with 2 cameras and 4–8 short clips total.
- Include at least one split recording from each camera.
- Prefer clips that overlap in real recording time and contain the same audible event (speech, applause, music cue or a clear impact).
- Include camera-original audio on the clips used for synchronization. A no-audio clip belongs in a separate negative/exception test.
- Keep each camera's clips under a stable parent folder name. The current media model derives the camera ID from the immediate parent folder, so files placed flat in one folder will not become separate cameras automatically.
- Record an independent reference cue and approximate offset for each camera in the report. Do not use Studio AI's own result as the only ground truth.
- After the two-camera baseline passes, repeat with 3 cameras, then 4 cameras, and only then expand the sample size.

Do not mix silent, weak-audio, or unrelated recordings into the first baseline set. Test those separately so a rejected edge does not make the entire baseline graph disconnected.

### 2.3 Build a read-only FFprobe inventory from the staged copies

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\build_real_test_inventory.ps1 -SourceRoot "E:\StudioAI_RealTest\Job01\source" -OutputRoot "E:\StudioAI_RealTest\Job01\output" -InventoryPath "E:\StudioAI_RealTest\Job01\output\ffprobe-inventory.json" -MediaFiles @(
  "CAM_A\sample_A_001.mp4",
  "CAM_A\sample_A_002.mp4",
  "CAM_B\sample_B_001.mp4",
  "CAM_B\sample_B_002.mp4"
)
```

The builder verifies the pinned FFprobe binary against `tools/ffmpeg/VERSION.lock`, probes only the explicitly selected staged copies, hashes each staged file before and after probing, and writes a `READ_ONLY_MEDIA_TECHNICAL_INVENTORY` JSON report. It refuses to overwrite an existing inventory file.

Create a job-local config file outside the repository (do not edit `configs/local.yaml`):

```powershell
@"
source_roots:
  - "E:/StudioAI_RealTest/Job01/source"
output_root: "E:/StudioAI_RealTest/Job01/output"
"@ | Set-Content -LiteralPath "E:\StudioAI_RealTest\Job01\local.test.yaml" -Encoding UTF8
```

Then run the existing doctor, ingest and auto pipeline only against this job-local config and staged source:

```powershell
.\.venv\Scripts\python.exe -m wedding_editor.cli doctor --config "E:\StudioAI_RealTest\Job01\local.test.yaml"
.\.venv\Scripts\python.exe -m wedding_editor.cli ingest build --inventory "E:\StudioAI_RealTest\Job01\output\ffprobe-inventory.json" --config "E:\StudioAI_RealTest\Job01\local.test.yaml"
$index = Get-ChildItem "E:\StudioAI_RealTest\Job01\output\ingest-*\media_index.json" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $index) { throw "No media index was generated." }
.\.venv\Scripts\python.exe -m wedding_editor.cli auto --index $index.FullName --config "E:\StudioAI_RealTest\Job01\local.test.yaml" --sequence-name "Studio AI Real Test"
```

The auto command writes its job output under the isolated `output` root. Do not point the config at the original media directory or the user's normal output directory.

### 2.4 Verify before and after the test

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\real_test_preflight.ps1 -Action Verify -ManifestPath "E:\StudioAI_RealTest\Job01\media-manifest.json"
```

Run Verify once immediately after staging and again after the Premiere test. If `-ProtectedProject` was supplied during Stage, its original project hash is also compared. Any FAIL means stop: do not continue, clean up, or overwrite anything. Preserve the evidence and investigate.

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
| RT-15 | Variable audio-clock drift | Use a long, independently characterized recording pair; report local offsets/ppm and block timeline generation when drift is detected or evidence is insufficient | Known drift is flattened into a constant offset, or no review gate is raised |

### Explicit limitation

Windowed audio-clock drift detection is implemented in the synchronization runner and is covered by synthetic stable-clock, variable-clock and review-gate tests. It reports local offsets and drift ppm but does not correct or time-warp media. Detected drift, unreliable local windows, or insufficient drift evidence blocks timeline-plan generation and requires review. RT-15 validates the detection and fail-closed behavior on the Windows test workstation; it does not validate automatic correction.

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
- RT-01 through RT-15 have evidence and no unresolved P0 failure.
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
