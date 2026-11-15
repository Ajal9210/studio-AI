# GUI Synthetic End-to-End Validation - 2026-11-14

## Scope

Validated the desktop GUI workflow using only newly generated synthetic media. No user media, Premiere project, or Premiere process was involved.

## Synthetic inputs

- Video: synthetic lavfi test pattern, H.264, 640x360, 25 FPS, 8.0 seconds, with AAC original audio.
- Music: synthetic sine-wave WAV, 48 kHz stereo, 8.0 seconds.
- Creative profile: social_reels, 1080x1920, 30 FPS.
- Render preset: h264_delivery.
- Pinned FFmpeg/FFprobe: 9.0.2-essentials_build.

Workspace:
- SOURCE: E:\Wedding_Editor_Output\gui-e2e-synthetic-20261114-r2\source
- OUTPUT: E:\Wedding_Editor_Output\gui-e2e-synthetic-20261114-r2\output

## GUI workflow

1. Started the real Tk GUI window with the synthetic media index selected.
2. Approved the GUI's AI Auto Montage confirmation.
3. AI analysis completed: 1 video, 1 detected scene, 1 selected shot, music found.
4. GUI accepted the protected RenderJob manifest and enabled the final-render button.
5. Approved the final-render confirmation.
6. GUI worker executed the actual pinned FFmpeg render, delivered progress events, and reported the QC-complete output.

## Output and QC

- Output: E:\Wedding_Editor_Output\gui-e2e-synthetic-20261114-r2\output\auto-edit-20261114-235404\final.mp4
- Container: MP4
- Video: H.264, 1080x1920, 30/1 FPS, 240 frames
- Audio: AAC, 48 kHz, stereo
- Duration: 8.0 seconds
- Size: 1,890,947 bytes
- GUI progress: 100%
- FFprobe QC: PASS, no issues
- Receipt: E:\Wedding_Editor_Output\gui-e2e-synthetic-20261114-r2\output\render-receipts\auto-edit-20261114-235404.json
- Output SHA-256: 2e5839dd8d5013582388ac409224b9bc9f4de74556160673c84195513fc69cc7
- Receipt output SHA-256 matches the final MP4.

Source integrity:
- synthetic_camera.mp4: 4aacdded7b10144c0d2973960eb9f620d3586d5e1654cbdab6fee79de56ef553
- synthetic_music.wav: e1254ace9897677a4e452bf5980c24ac7df8f21b54567fdec1962215895b973e
- Source hashes before and after the GUI workflow matched.

## Bug found and corrected

The first GUI-driven attempt detected an invalid equality check in the filter-graph compiler. Native source frames and sequence frames are different timebases: 200 frames at 25 FPS represent 8 seconds and correctly map to 240 frames at 30 FPS.

The compiler now uses rational Fraction arithmetic and half-up conversion to verify duration in the sequence timebase. It accepts valid FPS conversion and rejects a true duration mismatch. Regression tests cover both cases.

The first failed attempt's generated analysis artifacts remain preserved. No partial output or failed-attempt artifacts were deleted or overwritten.

## Final validation

- Full test suite: 876 passed.
- Ruff check: PASS.
- Ruff format check for changed Python files: PASS.
- Mypy: 67 source files, no issues.
- No Premiere launch, import, or project modification.
- No cloud transfer.
- No user source media accessed.
