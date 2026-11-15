# AI EDL to RenderJob Adapter Contract

## Purpose

`wedding_editor.render.edl_adapter.build_render_job_from_edl` bridges the current
AI pipeline's immutable EDL v2 output to the V1 renderer's immutable `RenderJob`.
It is metadata-only and does not inspect, hash, open, copy, move, rename, or modify
source media or output files.

## Accepted subset

- EDL sequence FPS, width, and height exactly match the selected creative profile.
- At least one EDL item exists.
- Every item is `VIDEO` on track 1 with playback speed 1.0.
- Every incoming and outgoing transition is a zero-duration hard cut.
- Every media ID resolves to a matching trusted `ResolvedMediaAsset`.
- The trusted asset is video, its source FPS matches the EDL item, and its indexed
  duration covers the selected source range.
- The resulting V3 timeline passes the existing fail-closed render preflight.
- Output path and job identity pass the existing `RenderJob` validation.

## Fail-closed behavior

Titles, intros/outros, secondary tracks, speed changes, transitions, missing or
mismatched media identities, sequence/profile mismatches, and invalid output
paths are reported as blockers. Unsupported EDL features are never silently
omitted from a supposedly ready render job.

The adapter copies the already supplied SHA-256 value from the trusted media
index into the render plan. It does not calculate or independently verify that
hash. The executor remains responsible for checking the source hash before and
after rendering. Native source-frame ranges and sequence-frame ranges stay
distinct; the filter-graph compiler verifies their rational duration conversion
rather than requiring equal raw frame counts.

## Current limitations

This is a bridge for the existing EDL v2 AI output, not proof that the complete
AI workflow is ready for rendering. The current EDL builder selects quality-
filtered shots in source-document order. Beat-aware planning and semantic shot
selection remain incomplete. The V1 renderer supports original-audio and one
selected-music mix on MAIN_VIDEO hard cuts; B-roll, overlays, subtitles,
transitions, and color processing remain unsupported.

No real media was opened and no FFmpeg or Premiere process was launched while
implementing or testing this adapter.


## Audio mapping extension

The EDL adapter attaches every indexed audio stream from each selected video clip as ORIGINAL_AUDIO, preserving the corresponding video input index and source range converted to native samples. It can also accept one trusted external `ResolvedAudioAsset` as MUSIC, appended after video inputs and placed from sequence frame zero. Non-zero audio start offsets or insufficient original-audio duration fail closed. Music defaults to -12 dB; original audio defaults to 0 dB.
