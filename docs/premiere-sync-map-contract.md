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
- Source policy: `read_only`; automatic alignment: `false`.

## Required payload
```json
{
  "schema": "studio-ai-verified-sync-map/1",
  "status": "verified",
  "sequence_timebase": {"fps_num": 25, "fps_den": 1},
  "reference_camera": "CAM_A",
  "source_policy": "read_only",
  "automatic_timeline_alignment": false,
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
2. Require two or three cameras, exactly one declared reference camera, and zero relative offset/drift for the reference.
3. Export is eligible only when status is `verified`, all candidate drift estimates are verified, every segment is `ok`, and no unresolved uncertain ranges remain.
4. Keep time in integer frames at the declared rational timebase. Do not round-trip final positions through floating-point seconds.
5. Re-check source size and SHA-256 immediately before any future XML export. If identity differs, abort.
6. Any future XML must be created only inside the configured OUTPUT root using SafeWriter, with a unique filename. Never overwrite an existing output.
7. Premiere Bridge remains an explicit, user-confirmed import. No silent import, retime, save, or close action.

## Current implementation boundary
`analysis.sync_map.validate_verified_sync_map` validates and normalizes this contract. It does not yet generate FCP7 XML or send Bridge commands. That next stage requires source identity re-check and a separate explicit confirmation flow.
