# Render Filter-Graph Contract (V1)

## Scope

`wedding_editor.render.filtergraph` compiles an immutable `RenderPlan` and matching `RenderPreset` into a pure FFmpeg `-filter_complex` expression. It does not execute FFmpeg, inspect files, or write outputs.

## Supported operation

- One or more already-resolved MAIN_VIDEO inputs.
- Native source-frame trimming using `trim=start_frame/end_frame`.
- Timestamp reset for each clip using `setpts=PTS-STARTPTS`.
- Consistent profile scaling/cropping or padding, sample aspect ratio normalization, rational FPS normalization, and explicit BT.709 range/primaries/transfer/colorspace metadata via `setparams`.
- Hard-cut concatenation using the FFmpeg `concat` filter.
- One output video label: `[vout]`.

## Safety and validation

- Plan and preset IDs must match.
- Inputs must be in record order, contiguous, and non-overlapping.
- Source ranges are measured in native source frames; record ranges are measured in sequence frames. Their rational durations must agree after half-up conversion to the sequence timebase. Raw frame counts may differ when source FPS and sequence FPS differ (for example, 200 frames at 25 FPS becomes 240 frames at 30 FPS).
- Stream selectors are restricted to the `v:<index>` form before they are embedded in the filter graph.
- The final record frame must equal `RenderPlan.total_frames`.
- No user-provided shell fragments or arbitrary filter strings are accepted.

The compiler returns a filter graph string only. A future executor must pass it as a single argument to a subprocess with `shell=False`, construct input arguments separately, enforce output no-clobber behavior, verify source hashes immediately before execution, and run FFprobe/QC after rendering.

## Excluded from V1

Voiceover, SFX, B-roll, overlays, titles, transitions, speed changes, and creative color looks are not compiled. Original audio and one selected music asset are supported by the audio graph extension below. Preflight must reject unsupported timeline structures rather than silently omit them.

## Verification

`tests/unit/test_render_filtergraph.py` uses synthetic plan objects. A separate controlled synthetic end-to-end render was executed with the pinned FFmpeg 9.0.2 binaries; see `docs/synthetic-render-validation-20261114.md`.


## Audio mixing extension

When audio inputs exist, the compiler trims in native samples, resets timestamps, resamples to the preset sample rate, converts to stereo, applies gain/pan/fades, delays by sequence sample position, and pads/trims each input to exact output sample length. Pan expressions use FFmpeg coefficient-first syntax (`1.000000*c0`), not channel-first multiplication. It mixes with `amix` and a 0.95 peak limiter, emitting `[aout]`. The compilation report includes expected audio samples and counts external audio assets in FFmpeg input mapping. With no audio inputs, no audio graph is emitted.
