# Premiere read-only sequence snapshot contract

Status: Draft 1, synthetic host validation only
Schema: `studio-ai-premiere-sequence-snapshot/1`

## Purpose

Provide a read-only diagnostic view of the active Premiere sequence after an explicitly confirmed import. This snapshot is not an import command, does not prove that a particular handoff was imported, and must not be treated as an authorization token.

## Top-level fields

- `schema`: exact schema identifier
- `status`: `read`, `unavailable`, or `error`
- `read_only`: true
- `project_modified`: false when status is read
- `source_media_modified`: false when status is read
- `sequence`: sequence metadata when status is read
- `video_tracks`: ordered video track snapshots
- `audio_tracks`: ordered audio track snapshots

## Sequence fields

- `name`: sequence name when exposed by Premiere
- `sequence_id`: sequence ID when exposed
- `timebase_ticks`: raw Premiere timebase value
- `fps_estimate`: calculated as 254016000000 / timebase_ticks when numeric and positive
- `frame_width`, `frame_height`: reported sequence dimensions when exposed

The FPS field is an estimate derived from the reported timebase. It must be checked against the exact Premiere version and sequence settings before being used as a release gate.

## Track and clip fields

Each track contains `index`, `clip_count`, and `clips`. A clip contains:

- `name`
- `start_seconds`, `end_seconds`
- `in_seconds`, `out_seconds`
- `media_name`, `media_path`

Fields may be null when the installed Premiere scripting API does not expose them. A read error on one track must not silently become a PASS. The consumer must mark incomplete metadata as REVIEW_REQUIRED.

## Safety and interpretation

- The inspector may only read the active project/sequence and media path strings.
- No import, save, close, relink, trim, move, rename, delete, or write operations are permitted.
- A snapshot of the active sequence does not prove which handoff package was imported.
- Before comparison, bind the snapshot to a completed import result, the Bridge command ID, preflight receipt ID, and exact XML SHA-256.
- Never auto-correct a mismatch. Report it for human review.
- Do not access source file contents or compute hashes in the Premiere host inspector.

## Implementation state

`premiere-extension/host.jsx::inspectActiveSequence` produces the schema using defensive property reads and a small JSON serializer compatible with older ExtendScript engines.

`tools/sync_validation/test_premiere_host_snapshot.js` runs the inspector in a mocked host environment. It checks track/clip metadata, missing-sequence handling, absent optional properties, JSON escaping, and zero mutation calls.

## Not yet verified

- Actual field availability and types across supported Premiere Pro versions.
- Whether timebase values and calculated FPS match Premiere's displayed sequence FPS for all fractional rates.
- Whether every clip type (nested sequences, multicam source clips, stills, audio-only, offline media) exposes the same fields.
- Whether the CEP host response size is safe for large sequences.

No actual Premiere process or user project was used for this draft.
