# Premiere Sync Map Contract (Draft 2)

## Purpose
Define the fail-closed hand-off between verified Multicam Sync results and the local Premiere Bridge. The validator is data-only: it does not contact Premiere or modify a project.

## Contract identity
- Schema: `studio-ai-verified-sync-map/1`
- Timebase: integer sequence frames plus rational FPS numerator/denominator.
- `cameras` contains every camera, including the reference camera.
- Reference camera: explicit stable camera ID, zero relative offset, zero drift, `drift_status=reference`.
- Candidate camera: integer offset frames, finite confidence, estimated drift in ppm, verified segments, and no unresolved uncertainty.
- Media identity: source-relative path, byte size, and SHA-256 captured during read-only ingest.
- Positive offset: candidate camera starts later than the reference camera.
- Source policy: read_only; automatic timeline alignment: true only for fully verified windowed multicamera results.

## Required payload
```json
{
  "schema": "studio-ai-verified-sync-map/1",
  "status": "verified",
  "sequence_timebase": {"fps_num": 25, "fps_den": 1},
  "reference_camera": "CAM_A",
  "source_policy": "read_only",
  "automatic_timeline_alignment": true,
  "cameras": [
    {
      "camera_id": "CAM_A",
      "source": {"relative_path": "CAM_A/clip.mp4", "size_bytes": 1000, "sha256": "64 lowercase hex chars"},
      "offset_frames": 0,
      "drift_ppm": 0,
      "confidence_db": 20,
      "drift_status": "reference",
      "segments": [{"reference_start_frame": 0, "offset_frames": 0, "confidence_db": 20, "status": "ok"}],
      "uncertain_ranges": []
    },
    {
      "camera_id": "CAM_B",
      "source": {"relative_path": "CAM_B/clip.mp4", "size_bytes": 1000, "sha256": "64 lowercase hex chars"},
      "offset_frames": 12,
      "drift_ppm": 120,
      "confidence_db": 18,
      "drift_status": "estimated",
      "segments": [{"reference_start_frame": 0, "offset_frames": 12, "confidence_db": 18, "status": "ok"}],
      "uncertain_ranges": []
    }
  ]
}
```

## Validation rules
1. Reject unknown schema versions, invalid rational FPS, duplicate camera IDs, missing reference camera, malformed hashes, absolute/traversal paths, negative sizes, non-finite numeric values, or unsupported statuses.
2. Require two to four cameras, exactly one declared reference camera, and zero relative offset/drift for the reference.
3. Export is eligible only when status is `verified`, all candidate drift estimates are verified, every segment is `ok`, and no unresolved uncertain ranges remain.
4. Keep time in integer frames at the declared rational timebase. Do not round-trip final positions through floating-point seconds.
5. Re-check source size and SHA-256 immediately before any future XML export. If identity differs, abort.
6. Any future XML must be created only inside the configured OUTPUT root using SafeWriter, with a unique filename. Never overwrite an existing output.
7. Verified timeline placement is enabled. Premiere Bridge still requires a separate explicit user confirmation before importing the generated sequence. No silent import, retime, save, or close action.

## Current implementation boundary
`analysis.sync_map.validate_verified_sync_map` validates and normalizes this contract. It does not yet generate FCP7 XML or send Bridge commands. That next stage requires source identity re-check and a separate explicit confirmation flow.


## Builder integration (implemented)
`analysis.sync_map.build_verified_sync_map` converts the current `ai-editor-audio-sync/1` report into this contract only when:
- The report is fully `synchronized` and uses `windowed_multicam`, not pairwise fallback.
- Every candidate camera has `status=ok`, no manual-review flag, verified drift, and only `ok` segments.
- The report's camera-to-relative-path map matches the source SHA-256 manifest (`source-manifest/1`); size and digest are copied from that manifest.
- Source paths are relative and traversal-free. Missing or mismatched manifest entries fail closed.

The builder is still data-only. It does not read source media, create XML, or contact Premiere. The alignment flag is true only after a fully synchronized windowed multicamera report passes every validation gate. The manifest binding proves which source files the report refers to; a future export stage must still re-check their current hashes immediately before writing an output artifact.

## Multicam Timeline adapter (implemented, not yet imported)

`analysis.multicam_timeline.build_multicam_timeline` converts a verified Sync Map into a multi-track Timeline V3 and the media manifest consumed by the existing FCP7 XML serializer.

Current safe-export boundary:
- One video track per camera; reference camera is the single MAIN_VIDEO lane, other cameras are BROLL lanes.
- The camera source identity path must exactly match the Sync Map path and supplied metadata.
- Source and sequence frame rates must match.
- Only constant frame offsets are representable. Non-zero clock drift and variable segment offsets are rejected because the current timeline model cannot express continuous retiming safely.
- Positive offset places the candidate clip later on the sequence; negative offset trims its source in-point.
- This adapter is metadata-only. It does not hash or open media, write an XML file, or contact Premiere. The caller must perform a fresh source SHA-256/size re-check before writing an export artifact.
- FCP7 XML serialization is delegated to the existing `build_fcp7_xml_v3` implementation.

Tests cover positive and negative offsets, XML serialization, camera-set/path mismatch, non-zero drift, and variable offsets. This is not yet a Premiere Bridge import or a real-project validation.

### Read-only source verification before XML serialization

`analysis.multicam_timeline.build_verified_multicam_xml` now wraps the Timeline V3 adapter and existing FCP7 XML serializer. It resolves each approved relative source path under the supplied source root, checks file size and SHA-256 against the verified Sync Map before serialization, and repeats the checks after serialization. It returns XML text only; it does not write an artifact or send a Bridge command. The future OUTPUT-only writer and user-confirmed Bridge import remain separate steps.

Synthetic tests create temporary fake media files, verify matching hashes, and prove the source bytes remain unchanged. A mismatched source hash is rejected.

### Safe OUTPUT-only XML export

`export_verified_multicam_xml` now writes the verified FCP7 XML through the existing `SafeWriter`. The output root must be separate from the source root; relative output paths are validated by SafeWriter; existing files are rejected rather than overwritten. Source file size and SHA-256 are checked before and after XML serialization. The function returns the output path but does not launch Premiere or Bridge.

Regression tests use temporary synthetic camera files only and cover successful output, no-overwrite behavior, unchanged source bytes, and rejection of an output root nested under the source root.

## Verified Premiere hand-off package (2026-11-15)

`analysis.multicam_timeline.export_verified_multicam_handoff` now creates a review-only package under a dedicated OUTPUT root. The package contains `timeline.xml` and `handoff.json`. The manifest records schema `studio-ai-premiere-handoff/1`, ready-for-review status, read-only source policy, XML SHA-256, canonical verified Sync Map SHA-256, and every camera's media ID, relative source path, byte size, and SHA-256.

Safety boundary:
- Source and OUTPUT roots must be separate.
- XML is built only after before/after source size and SHA-256 checks.
- Both artifacts are written through SafeWriter with overwrite disabled.
- The manifest explicitly sets `automatic_import=false` and `import_requires_user_confirmation=true`.
- No Premiere process, project, Bridge command, or Media Encoder session is opened or changed.
- If a write is interrupted, the package is incomplete and must fail manifest validation; it is not import-ready.

Validation: 37 targeted tests across multicam timeline, Sync Map, and FCP7 XML exporter passed. Ruff, Mypy, and `git diff --check` are run separately before commit.
