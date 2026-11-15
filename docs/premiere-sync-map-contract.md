# Premiere Sync Map Contract (Draft 1)

## Purpose
Define the hand-off between Studio AI's verified Multicam Sync result and the local Premiere Bridge. This is a data contract only: it does not send commands to Premiere and does not modify any Premiere project.

## Contract identity
- Schema: `studio-ai-verified-sync-map/1`
- Timebase: integer sequence frames plus rational FPS numerator/denominator.
- Reference camera: explicit stable camera ID.
- Media identity: source-relative path, byte size, and SHA-256 captured during read-only ingest.
- Positive offset: candidate camera starts later than the reference camera.
- Source policy: `read_only`; automatic alignment: `false` until user confirmation.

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
      "camera_id": "CAM_B",
      "source": {"relative_path": "CAM_B/clip.mp4", "size_bytes": 0, "sha256": "64 lowercase hex chars"},
      "offset_frames": 12,
      "drift_ppm": 120.0,
      "confidence_db": 18.0,
      "drift_status": "estimated",
      "segments": [
        {"reference_start_frame": 0, "offset_frames": 12, "confidence_db": 18.0, "status": "ok"}
      ],
      "uncertain_ranges": []
    }
  ]
}
```

## Validation rules before Bridge export
1. Reject unknown schema versions, invalid FPS, duplicate camera IDs, missing reference camera, malformed hashes, negative sizes, non-finite offsets/confidence/drift, or unsupported status values.
2. Require at least two cameras and exactly one reference camera. The reference camera has zero relative offset and zero relative drift.
3. Export only when the overall status is `verified`, every camera has sufficient confidence, and no unresolved uncertain ranges remain. Otherwise return a diagnostic report and require manual review.
4. Keep all times in integer frames at the declared rational timebase. Do not round-trip through floating-point seconds for the final XML.
5. Re-check source size and SHA-256 immediately before export. If identity differs, abort without touching the source or Premiere project.
6. Generate an XML file only inside the configured OUTPUT root using SafeWriter. Never overwrite an existing output; choose a new unique filename.
7. Bridge command remains an explicit, user-confirmed import of a validated FCP7 XML. Bridge must not silently import, retime, save, or close a project.

## Implementation boundary
This branch owns this contract and its documentation. The algorithm and synthetic stress validation are separate workstreams. No Premiere process, active project, CEP panel, or source media is touched by this draft.
