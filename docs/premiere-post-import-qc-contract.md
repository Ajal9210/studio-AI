# Premiere post-import QC receipt contract

Status: Draft 1, schema proposal only
Date: 2026-11-15

## Purpose

After a user explicitly imports a verified handoff package into Premiere, a later QC stage may compare the imported sequence against the exact handoff XML. QC is observational only. It must not repair, re-time, relink, save, or otherwise modify the active project.

## Receipt schema

Schema identifier: `studio-ai-premiere-post-import-qc/1`

Required top-level fields:

- `command_id`: 32-character command ID from the Bridge import command
- `receipt_id`: 32-character preflight receipt ID
- `handoff_xml_sha256`: SHA-256 of the exact XML that was confirmed
- `checked_at`: timestamp string with timezone
- `status`: `pass`, `review_required`, or `fail`
- `read_only`: must be true
- `project_modified`, `source_media_modified`, `auto_repair`: must all be false
- `checks`: one result each for the seven required check IDs below

Required checks:

1. `sequence_fps`
2. `video_track_count`
3. `audio_track_count`
4. `clip_count`
5. `media_identity`
6. `clip_durations`
7. `clip_offsets`

Each check carries `status` (`pass`, `warn`, `fail`), `expected`, and `actual`. Summary status is deterministic: any fail means fail; otherwise any warn means review_required; otherwise pass.

## Safety rules

- A QC receipt is evidence, not an instruction to modify the project.
- A mismatch must be reported, never auto-corrected.
- No save/close/reopen operation is allowed in the QC stage.
- Do not infer that Premiere imported successfully merely because Bridge queued a command.
- The import result and the post-import QC result are separate records.
- QC must bind to the command, receipt, and exact XML hash to prevent stale-report reuse.

## Current implementation

`tools/sync_validation/validate_post_import_qc.py` validates the receipt structure and safety invariants using Python standard library only. It does not query Premiere, invoke ExtendScript, or claim that an import happened.

## Not implemented / requires future validation

- Reading actual sequence properties and clip metadata from Premiere ExtendScript.
- Mapping imported ProjectItems back to stable media IDs.
- Establishing whether the current CEP/ExtendScript version can expose every required field reliably.
- A post-import receipt endpoint and UI display.

These are intentionally deferred until a separate synthetic host/API compatibility investigation is completed. No Premiere installation or user project is touched by this contract work.
