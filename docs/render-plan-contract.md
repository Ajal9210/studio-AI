# Render Plan Contract (V1)

## Purpose

`wedding_editor.render.plan` defines immutable render-planning metadata and a metadata-only preflight. It does not execute FFmpeg, open media, calculate source hashes, copy files, or modify Premiere projects.

## V1 supported scope

- One enabled `MAIN_VIDEO` track.
- Enabled video clips on that track.
- Hard cuts only, with no timeline transitions.
- Unit-speed clips, as already enforced by Timeline V3.
- Fully resolved source assets supplied by a trusted local media index.
- Profile-derived output dimensions and rational frame rate.
- A selected, validated render preset.

## Fail-closed behavior

Preflight returns `ready=false` with explicit blocker codes if:

- The timeline sequence geometry or frame rate differs from the selected creative profile.
- There is not exactly one enabled MAIN_VIDEO track.
- Any other track is enabled, including B-roll, overlay, title, or audio tracks.
- Any transition is present.
- No enabled MAIN_VIDEO clips exist.
- An enabled clip cannot resolve to a matching media ID.
- The indexed media type, source duration, or source frame rate does not match the clip.
- A clip requests opacity or a color look that V1 cannot compile.

Unsupported features are never silently dropped. A blocked report has no render plan.

## Trusted media index

`ResolvedMediaAsset` is metadata supplied by the trusted local indexing layer. Its source path must be absolute and cannot contain parent traversal. Its SHA-256 must be a 64-character lowercase hexadecimal digest. The resolver does not open the path or independently verify that the digest matches the file; that verification belongs to the indexing/preflight layer before a future executor is authorized.

## Output job

`RenderJob` describes an absolute output path and validates its container extension and direct source-path collision. It does not create the destination, check filesystem existence, reserve a name, or write output. A future executor must use the existing no-clobber output policy and revalidate source identity immediately before execution.

## Current limitations

- No filter-graph compiler or FFmpeg process executor.
- No audio mixing, detached audio, subtitles, titles, overlays, B-roll, transitions, or color-look compilation.
- No media hashing or filesystem existence checks in this pure model.
- No actual render, source-media access, or Premiere test has been performed for this module.

## Tests

`tests/unit/test_render_plan.py` uses synthetic Windows paths and metadata only. It does not create or open source media files.


## Audio plan extension

RenderPlan now optionally carries trusted external `audio_assets` and timeline-positioned `audio_inputs`. Original audio streams are referenced through the associated video input index; external music assets are appended after the video inputs. Audio descriptors retain native sample ranges, sample rate, stream selector, sequence frame placement, gain, pan and fade settings. Audio source paths and hashes participate in RenderJob source/output collision checks.
