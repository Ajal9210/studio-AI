# Render Executor Contract (V1)

**Status:** executor and progress/cancellation integration implemented; verified with mocked runners/processes only. No real FFmpeg render has been executed.

## Scope

`src/wedding_editor/render/executor.py` executes only a validated `RenderJob` using the V1 MAIN_VIDEO hard-cut plan and matching render preset. It is not a general timeline renderer.

## Execution gates

1. Validate job ID, preset, output extension, target profile and rational FPS.
2. Require output to resolve inside `ProtectionPolicy.output_root` and reject source-path collisions.
3. Reject an existing output or receipt. Never use FFmpeg overwrite flags.
4. Require the configured pinned tools directory and resolve only `ffmpeg.exe` / `ffprobe.exe` from its verified manifest.
5. Hash each unique source through `SourceReader.check` and compare it with the immutable plan SHA-256.
6. Compile the pure MAIN_VIDEO filtergraph and pass each source as an explicit `-i` argument.
7. Execute FFmpeg through `run_tool_with_progress`: pinned verified executable, `Popen`, `shell=False`, `-n`, explicit input/output paths and a dedicated `-progress pipe:1`.
8. Drain FFmpeg progress stdout and diagnostic stderr concurrently so neither pipe can block the child. Parse each progress block against expected frames/duration; FFmpeg's end marker remains below 100%.
9. Observe the cooperative cancellation token while the child runs. Cancellation terminates, then after a bounded wait kills only the exact child process created by this call. It never targets processes by name or PID lookup.
10. Require a non-empty regular output file, recheck all source hashes, and run FFprobe metadata/frame-count inspection.
11. Reject any unexpected audio stream in V1. Validate container, codec, dimensions, rational FPS, pixel format, Rec.709 tags, duration and frame count.
12. Recheck source hashes after QC, hash the rendered output, then write a no-clobber JSON receipt through `SafeWriter`.

## Failure behavior

- Any failed gate raises an error and no success receipt is written.
- A partially written output is deliberately left untouched. The executor has no delete, rename or move behavior.
- A retry must use a new output path and job ID. Existing partial outputs are never overwritten.
- Receipt path collisions are checked before starting FFmpeg and are also protected by SafeWriter no-clobber semantics.
- No source file or Premiere project is an output target.

## Receipt

`karimov-render-receipt/1` records the job/profile/preset, UTC creation time, output path/hash/size, frame count/duration, pinned FFmpeg version, source paths/hashes/sizes and successful QC status.

## Progress and lifecycle primitives

`src/wedding_editor/render/progress.py` provides a thread-safe `RenderJobLifecycle`, cooperative `RenderCancellationToken`, and parser for FFmpeg `-progress` key/value records. Legal states are queued → preflight → rendering → verifying → completed, with failed/cancelled terminal exits. FFmpeg progress is capped at 99.9%; 100% is reserved for the executor's post-render QC and receipt commit. The cancellation token only signals intent; it does not terminate a process.

The lifecycle, progress parser and cancellation token are now connected to `execute_render_job`. The default FFmpeg path uses `run_tool_with_progress` and a dedicated `Popen` child with concurrent stdout/stderr draining. Progress callbacks receive parsed frame/time/speed updates; the executor emits 100% only after QC, source-integrity verification and receipt commit. The lifecycle reports preflight, rendering, verifying and terminal completed/failed/cancelled states. Injected test runners remain deterministic and do not launch or terminate processes.

The GUI and render queue are still not connected. The executor call remains synchronous from its caller's perspective; progress is delivered through the callback.

## V1 exclusions

Audio mixing/passthrough, B-roll, overlays, titles, transitions, color looks, subtitles, render queueing, GUI progress/cancel controls, GPU selection and visual/perceptual QC are not implemented. The V1 executor emits a silent MAIN_VIDEO render.

## Test boundary

`tests/unit/test_render_executor.py`, `tests/unit/test_render_progress.py` and `tests/unit/test_runtime_guard_progress.py` use synthetic files, fake source readers, fake pinned-tool metadata, injected runners and a mocked `Popen`. They verify lifecycle transitions, callback completion, progress parsing, dual-pipe draining, child-only cancellation, no-clobber behavior, source hash mismatch/change, FFmpeg failure, FFprobe/QC failure, unexpected audio rejection and receipt commit ordering. They do not launch a real FFmpeg process or inspect user media.


## Audio execution extension

The executor appends trusted external audio assets after video inputs, maps `[aout]` when the plan contains audio, and otherwise retains `-an`. It includes audio asset paths in pre/post SHA-256 checks and runtime input allowlists. FFprobe must report the preset audio codec, sample rate and channel count when audio was planned; unexpected audio is rejected when the plan is silent. The receipt records `audio_included`.
