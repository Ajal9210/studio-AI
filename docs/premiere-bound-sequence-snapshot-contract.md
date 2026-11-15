# Bound Premiere sequence snapshot contract

Status: Draft 1, synthetic-only validation
Envelope schema: `studio-ai-premiere-bound-sequence-snapshot/1`

## Why an envelope is required

A read-only snapshot of the active Premiere sequence cannot identify which handoff was imported. Consumers must not infer package identity from the sequence name, media paths, or current active sequence alone.

The envelope carries an explicit `import_binding`:
- `state` must be `completed`, never merely queued or pending
- `command_id` is the exact Bridge import command ID
- `receipt_id` is the exact Bridge preflight/confirmation receipt ID
- `handoff_xml_sha256` is the SHA-256 digest from that confirmed handoff

The nested `snapshot` is the existing `studio-ai-premiere-sequence-snapshot/1` payload. The validator checks structure and binding shape. It does not prove that the supplied binding was actually emitted by the Bridge or that Premiere imported the XML. That provenance must come from a separately validated completed import result.

## Validation outcomes

- `snapshot_valid`: structurally complete, read-only snapshot with a usable FPS estimate and at least one video clip.
- `review_required`: valid structure but incomplete/unknown metadata, a track read error, missing FPS, missing media path/timing, or no video clips.
- Invalid binding, malformed types, duplicate track indexes, inconsistent clip counts, non-finite/negative times, or reversed durations are rejected.

A valid snapshot is not itself a post-import QC PASS. It must later be compared against the exact handoff manifest/XML and the completed Bridge result. Never auto-correct Premiere state.

## Safety

The validator reads only a JSON diagnostic artifact. It never opens media, contacts Premiere, imports XML, writes projects, repairs sequences, or accesses source contents.

## Validation coverage

`tools/sync_validation/test_bound_sequence_snapshot.py` covers valid binding, pending import rejection, malformed identifiers, unavailable/error snapshots, partial/null metadata, duplicate track indexes, clip-count mismatch, invalid timing, path shape, mutation claims, and read errors.

No real Premiere process, CEP installation, project, or source media is used.
