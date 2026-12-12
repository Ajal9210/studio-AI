# Studio AI Multicam Sync

## Current implementation

The first implementation is a read-only audio synchronization pass for two or
three camera recordings. The first camera in sorted camera-folder order is the
reference. FFmpeg extracts mono PCM WAV files into the protected output folder;
source files are hashed before and after extraction.

For supported two/three-camera recordings, `analysis.multicam_sync` performs:

1. A coarse cross-correlation pass to estimate the initial camera offset.
2. Repeated local waveform-envelope comparisons over overlapping time windows.
3. A per-window offset and confidence result.
4. A linear drift estimate in parts per million (ppm), using only reliable windows.
5. Manual-review flags for low-confidence windows or implausible drift.

The sync report preserves the existing `ai-editor-audio-sync/1` schema and adds
`sync_mode`, `drift_ppm`, `drift_status`, `segments`, and
`uncertain_segments` fields. Very short clips and camera sets larger than three
continue through the legacy pairwise offset path for compatibility.

## Safety and current limitations

- Original video/audio files are SOURCE and read-only.
- Extracted WAVs and JSON reports are OUTPUT artifacts only.
- No original file is moved, renamed, deleted, or overwritten.
- No Premiere timeline is changed automatically. The report is diagnostic only.
- The first release uses waveform-envelope correlation; it does not yet expose
  semantic sound-event labels or visual slate/flash matching.
- Drift is estimated only when at least two local windows meet the confidence
  threshold. Otherwise the report says `insufficient_windows`.
- Low-confidence and uncertain sections must be reviewed before any timeline
  alignment is treated as verified.

## Next implementation stages

1. Add explicit shared-event markers and improve matching when cameras have
   different audio gain, noise, or intermittent audio.
2. Validate drift against longer synthetic recordings with controlled clock skew.
3. Add a verified sync-map contract with per-camera offsets, drift correction
   points, and uncertainty ranges.
4. Export that verified map to the Premiere Bridge only after validation;
   never silently retime or overwrite source media.
