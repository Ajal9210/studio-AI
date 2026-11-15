# Multi-Track Timeline Architecture (B1)

**Status:** Architecture decision, ready for implementation planning.  
**Scope:** Domain model and interchange contract only. This document does not claim that multi-track editing, transitions, color processing, audio mixing, or Premiere timeline delivery are implemented.

## 1. Goals and non-goals

The timeline must represent a complete non-destructive edit as a deterministic, versioned project document. It must support multiple video and audio tracks, source audio preservation, B-roll, voiceover, music, sound effects, subtitles/titles, transitions, clip-level transforms, and color-look intent. The same canonical timeline must be usable by validation, preview/render planning, and Premiere export adapters.

This architecture does not prescribe a particular GUI toolkit, rendering engine, codec, AI model, or Premiere scripting mechanism. It does not authorize reading or processing any real user media during model implementation or unit tests.

## 2. Architectural decision

Keep the existing `EDL`, `EDLSchema`, and `TimelineItem` contracts as the current single-track-compatible interchange model. Do not silently expand their meaning or change `EDLSchema.schema_version = 2` in place.

Introduce a separate versioned canonical domain document, provisionally named `TimelineProject` with schema identifier `ai-editor-timeline/1`. A later migration adapter may convert the currently supported EDL into this model. The old EDL remains readable until an explicit migration and compatibility release is approved.

Recommended module boundaries:

- `core/timeline_models.py`: immutable validated domain models and enums only.
- `analysis/timeline_builder.py`: pure construction helpers from edit decisions and selected assets.
- `analysis/timeline_validation.py`: cross-reference, overlap, handle, timing and track invariants.
- `analysis/timeline_migration.py`: explicit EDL v2 to timeline v1 conversion, when implemented.
- `premiere` / export adapter: maps the canonical model to target interchange formats; must not own editing decisions.

Implementation may consolidate modules if the repository's existing structure warrants it, but the domain model must remain independent of Tkinter, Premiere, FFmpeg and filesystem writes.

## 3. Timebase and coordinate system

- All timeline positions and durations are integer sequence frames. Never store floating-point seconds as authoritative edit positions.
- Sequence frame rate is an exact positive rational pair: `fps_num / fps_den` (for example 30000/1001).
- Source in/out positions are integer frames in the source media's own rational frame rate.
- Audio sample positions, where sample-accurate placement is required, are integer samples with an explicit sample rate. Do not pretend audio samples are video frames.
- Intervals are half-open: `[start, end)`. Duration is `end - start`; adjacent clips can meet exactly without overlap.
- Conversion between source frames, sequence frames and audio samples must use rational arithmetic and a single documented rounding policy. Preserve the original exact values where possible; record any unavoidable quantization in validation diagnostics.
- Negative timeline positions are forbidden in v1. If pre-roll is later needed, it requires a schema change.

## 4. Track model

A sequence contains an ordered list of tracks. Each track has a stable ID, display name, kind, explicit order/index, enabled state, mute/solo state where applicable, and a collection of timeline clips or generators.

Supported v1 track kinds:

| Kind | Purpose | Typical content |
|---|---|---|
| `video` | Main picture | Primary edited camera footage |
| `video_overlay` | Picture above main video | B-roll, cutaways, picture-in-picture, overlays |
| `audio_source` | Original camera/camcorder sound | Embedded source audio, sync audio |
| `audio_dialogue` | Dialogue and voiceover | Narration, vows, speeches, interviews |
| `audio_music` | Music bed | Licensed/background music |
| `audio_sfx` | Effects and ambience | Impacts, room tone, sound design |
| `subtitle` | Timed text | Captions and subtitles |
| `graphics` | Visual generators | Titles, lower thirds, logos |

Track order is explicit and stable. Track IDs, not translated labels or numeric UI positions, are used for references. A track may be disabled for playback/export without deleting its content. A hidden or muted track remains in the project document.

## 5. Timeline clip model

Every clip has a stable `clip_id`, `track_id`, `kind`, and one content reference. A media clip references a stable `media_id`; a generated title/subtitle references a versioned generator payload. Do not put absolute machine-specific paths directly into clip identity.

Required timing fields:

- `timeline_start_frame`
- `timeline_end_frame`
- `source_in_frame` and `source_out_frame` for source-backed clips
- `source_fps_num` and `source_fps_den` for source-backed clips
- `playback_rate` as a positive rational value (default 1/1)

Optional presentation fields:

- `enabled`, `opacity` and compositing/blend intent
- transform: position, scale, rotation, anchor and crop, with explicit units
- audio: gain in a documented linear or dB representation, pan, channel mapping, fades and keyframes
- color: named look ID plus versioned parameters; never an unversioned free-form label alone
- effects: ordered, typed, versioned effect descriptors with validated parameter schemas
- provenance: originating shot/decision ID and optional human override reason

Source and timeline durations must agree with playback rate within the declared frame-quantization tolerance. A clip may not reference a missing media asset or a track of an incompatible kind.

## 6. Media and source-audio preservation

A media asset record contains stable ID, relative/managed reference, content hash when available, media type, source timebase, stream metadata and source-audio stream descriptors. A project may contain multiple streams from one source asset.

Original camera audio is a first-class source stream, not an optional afterthought. When a video clip is placed, the edit decision must explicitly state whether its linked source audio is retained, muted, detached, or replaced. The default policy for documentary/wedding capture is to preserve source audio unless the selected edit plan explicitly chooses otherwise. Muting is non-destructive; it never strips audio from the original file.

Audio clips may reference an audio stream independently while retaining a link to the same source asset and source time range. Sync offsets are represented as explicit timeline placement or a versioned sync relationship, never by changing the original media.

Music and SFX are separate tracks. Ducking is represented as automation/keyframes or a versioned side-chain intent, not destructive modification of source audio. Mixing/export must create new output files only.

## 7. Transitions and overlap rules

A transition is a first-class object associated with an adjacency/overlap between two clips on compatible tracks. It has a stable ID, type, duration in sequence frames, parameters, and explicit incoming/outgoing clip references.

Initial transition vocabulary may include `cut`, `dissolve`, `fade_from_black`, `fade_to_black`, `whip_pan`, `zoom_blur`, `glitch`, and `film_burn`. A `cut` has zero duration. Other transitions require a positive duration and a validated renderer/export capability.

A transition must not be represented only as decorative metadata on one clip. The validator must ensure that both clips exist, are on compatible tracks, and have enough source handles for the requested overlap. If handles are unavailable, reject or downgrade only under an explicit documented policy; never silently create black frames or consume unintended source content.

Track overlap is legal where the track kind permits compositing or mixing. Overlap on the primary sequential edit track must be explained by a valid transition; otherwise it is a validation error. Audio crossfades follow the same explicit model but use audio-time/sample constraints where needed.

## 8. Color and effect intent

Color is represented as a non-destructive, ordered effect stack. A named `color_look_id` (for example, `warm_cinematic`, `natural`, `brand_clean`) is only a preset reference. The preset must be versioned and resolve to explicit parameters before rendering/export.

The schema must distinguish:

1. creative intent (the requested look),
2. resolved parameters (the actual transform values), and
3. adapter support status (native, approximated, unsupported).

Premiere export must not claim an effect was applied if the adapter cannot express it. Unsupported effects produce a clear validation warning/error and remain visible in the project report. Never bake color into source media.

## 9. Subtitles and graphics

Subtitles are timed project objects or subtitle-track clips with stable IDs, text, language, start/end positions, style/template reference and optional speaker metadata. Timing uses sequence frames; generated SRT uses a documented conversion to milliseconds. SRT rounding must not alter the canonical frame positions.

Animated subtitle templates and lower thirds are versioned generators. Fonts, assets and templates are referenced by stable IDs and package versions, not by transient UI labels. Missing fonts/assets must be reported before export.

## 10. Sequence-level settings

The sequence owns width, height, rational frame rate, pixel aspect ratio, display aspect ratio, audio sample rate, channel layout, color space/transfer intent, and sequence duration policy. Defaults may be supplied by the selected creative profile, but once a project is created, its resolved sequence settings are project-local and must not silently change when global profile defaults are updated.

## 11. Validation invariants

The validator must reject:

- duplicate or empty IDs;
- references to missing tracks, media, streams, transitions, effects or generators;
- invalid or zero-length half-open intervals;
- source ranges outside known media duration;
- negative sequence positions in v1;
- incompatible track/content combinations;
- invalid playback rates or non-finite effect parameters;
- transitions with missing adjacency, insufficient handles or unsupported duration;
- source/timeline duration mismatch beyond documented quantization tolerance;
- invalid audio sample-rate/channel references;
- subtitle end positions not greater than start positions;
- project/schema versions that are not explicitly supported.

Warnings (not silent coercions) should cover unsupported adapter effects, unavailable optional assets, profile defaults that have not been resolved, and estimated rather than measured sync.

## 12. Premiere/export adapter contract

The canonical timeline is authoritative. Export adapters consume a validated immutable snapshot and produce an export package or interchange document. They do not edit the canonical timeline or source assets.

Each adapter returns a structured report containing:

- adapter name and version;
- source timeline schema version;
- exported track/clip/transition/effect counts;
- exact unsupported or approximated features;
- media relink requirements;
- warnings and errors;
- deterministic export artifact hashes where available.

The current FCP7 XML exporter supports only a restricted VIDEO-only subset. It must remain explicitly capability-gated until multi-track audio, transitions, color and subtitle serialization are implemented and validated. Never label an XML file as a complete multi-track export while any required track or effect has been omitted.

Premiere project import/replacement remains an explicit user-confirmed operation. The adapter must not silently mutate an open `.prproj` file. Real Premiere acceptance is a separate user-authorized integration test, not a unit test.

## 13. Original-media protection and output policy

- All source references are read-only.
- No timeline operation may rename, move, overwrite, delete or rewrite original photos, videos, audio or user `.prproj` files.
- Rendered media, proxies, waveform caches, thumbnails, XML and reports are new derived outputs under the configured output root or a managed application cache with an explicit retention policy.
- Output creation must use the existing protection policy and no-clobber writer. Existing user outputs are not overwritten by default.
- A project stores source identity and hashes where available so changed/missing sources can be reported; it does not “repair” sources by rewriting them.

## 14. Migration and rollout

1. Add the new schema and validation tests without changing existing EDL behavior.
2. Implement a deterministic EDL v2 to timeline v1 adapter: map the existing primary video sequence to one `video` track; map `music_id` only when the referenced asset and timing are actually known. Do not invent audio placement.
3. Round-trip test the supported subset and compare frame positions exactly.
4. Add audio/source-stream mapping and exporter support in a separate increment.
5. Add transitions/effects/subtitles only when both schema and adapter tests cover them.
6. Keep legacy EDL import until a documented deprecation window and migration report exist.

## 15. Acceptance criteria for implementation

- Domain model imports without Tkinter, Premiere, FFmpeg execution or filesystem side effects.
- Model is immutable and rejects unknown fields.
- Timing uses exact integer frames/rational rates; audio sample time is explicit.
- Multiple video and audio tracks can coexist and overlap under validated rules.
- Original source audio can be retained/muted non-destructively.
- Transition handles and unsupported effect capability are validated explicitly.
- Color/subtitle intent is versioned and cannot be silently dropped by an exporter.
- EDL v2 remains backward compatible until an explicit migration is approved.
- Tests use synthetic metadata only; no real customer media is opened or rendered.
- Source-protection tests prove no source write/move/rename/delete/overwrite path is introduced.

## 16. Current implementation boundary

The repository currently has `TimelineItem`, `EDLSchema` v2 and `EDL`, with integer-frame timing and a single continuous primary video track invariant. `TimelineItem` has a numeric track field and transition metadata, but the current FCP7 XML exporter rejects non-VIDEO items and does not provide the complete multi-track audio/transition/color/subtitle workflow described here. This document is a design contract, not evidence that those features already work.
