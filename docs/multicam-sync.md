# Studio AI Multicam Sync

## Current implementation

The current implementation is a read-only audio synchronization pass for two to
four camera recordings, when each camera has one continuous audio-bearing clip. The first camera in sorted camera-folder order is the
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
- Drift uses sub-frame peak interpolation for local window measurements; final timeline positions remain integer frames.
- Drift is estimated only when at least two local windows meet the confidence
  threshold. Otherwise the report says `insufficient_windows`.
- Low-confidence and uncertain sections must be reviewed before any timeline
  alignment is treated as verified.
- If a camera folder contains multiple audio-bearing clips, the runner now fails closed with `multi_clip_requires_clip_aware_sync`; it no longer silently selects only the longest clip. Clip-aware grouping and per-clip timeline mapping remain unimplemented.

## Next implementation stages

1. Add explicit shared-event markers and improve matching when cameras have
   different audio gain, noise, or intermittent audio.
2. Implement clip-aware grouping and time mapping for every clip in each camera folder.
3. Validate drift against longer synthetic recordings with controlled clock skew.
4. Add a verified sync-map contract with per-camera offsets, drift correction
   points, and uncertainty ranges.
5. Export that verified map to the Premiere Bridge only after validation;
   never silently retime or overwrite source media.
