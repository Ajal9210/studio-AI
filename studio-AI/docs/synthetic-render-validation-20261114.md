# Synthetic Render Validation ? 2026-11-14

## Purpose and scope

First real FFmpeg execution through the production `execute_render_job` path. This validation used generated synthetic inputs only. No user footage, personal audio, Premiere project, or Premiere process was involved.

## Inputs

- Synthetic moving-shape MP4, 640x360, 25 fps, 100 frames.
- Synthetic original-audio WAV, 48 kHz stereo, 4 seconds, 440 Hz test tone.
- Synthetic music WAV, 48 kHz stereo, 4 seconds, 880 Hz test tone.
- Music gain: -12 dB; original-audio gain: 0 dB.

Synthetic input folder: `C:\Users\DILSHO~1\AppData\Local\Temp\karimov-synthetic-source-mjfsyq4c`.

## Pinned tools

- FFmpeg/FFprobe version: `9.0.2-essentials_build`.
- `VERSION.lock` size and SHA-256 verification: PASS for both binaries.

## Final successful render

- Output: `E:\Wedding_Editor_Output\synthetic-validation-20261114-03\synthetic_av_validation.mp4`.
- Receipt: `E:\Wedding_Editor_Output\synthetic-validation-20261114-03\render-receipts\synthetic_av_20261114_03.json`.
- Preset: `h264_delivery`.
- Container/video: MP4 / H.264, 1920x1080, yuv420p, 25/1 fps, 100 frames.
- Color: TV range, BT.709 primaries, transfer and colorspace.
- Audio: AAC, 48,000 Hz, 2 channels. Original audio and music both mixed.
- Duration: 4.000 seconds.
- File size: 205,429 bytes.
- Output SHA-256: `1f11c9b32dbbb3f8c17eeb5377b41ae87a84ee72c6c8c1b50213f6bc00290d56`.
- Audio was separately decoded to PCM for signal verification: 48 kHz stereo, 192,000 samples/channel, 4.0 seconds; RMS 4438.37 and peak 6803 (non-silent). The WAV evidence is `synthetic_audio_qc.wav` in the same output folder.
- FFprobe QC: PASS, no issues.
- Output digest matched the committed receipt.
- All three source hashes matched the receipt after rendering.
- Progress callback reached 100%.

## Defects found and fixed by the live run

1. FFmpeg pan expressions were emitted in the wrong multiplication order. Fixed to coefficient-first syntax, for example `c0=1.000000*c0`. A regression assertion was added.
2. The first successful encode attempt did not carry BT.709 primaries/transfer metadata through the filter graph. Added explicit `setparams` metadata and a regression assertion.

## Preserved failed attempts

- `E:\Wedding_Editor_Output\synthetic-validation-20261114-01`: pan syntax failure occurred before FFmpeg created an MP4; the dedicated output folder remains empty. No receipt.
- `E:\Wedding_Editor_Output\synthetic-validation-20261114-02`: a 180,495-byte partial MP4 remains from the initial color-metadata QC failure. No receipt.
- Neither attempt was deleted, renamed, or overwritten.

## Limitations

This proves the V1 hard-cut video plus original-audio/music mixing path with synthetic inputs. It does not prove semantic AI quality, real wedding footage, every profile/preset, subtitle rendering, B-roll/overlays/transitions, or Premiere import/export. Those remain separate validation gates.
