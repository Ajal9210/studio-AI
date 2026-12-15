# Studio AI transcript and subtitle input

## Current capability

Studio AI 1.1.0 includes a validated, versioned transcript contract and a deterministic
SubRip (SRT) formatter. It accepts text and millisecond timecodes supplied by a human
or an external transcription system. It does **not** perform speech recognition,
speaker diarization, translation, or animated-caption generation yet.

## Transcript JSON

Use UTF-8 JSON with schema `studio-ai-transcript/1`:

```json
{
  "schema": "studio-ai-transcript/1",
  "language": "uz",
  "segments": [
    {"start_ms": 1250, "end_ms": 3400, "text": "Assalomu alaykum"},
    {
      "start_ms": 3550,
      "end_ms": 5200,
      "text": "Xush kelibsiz",
      "speaker": "Boshlovchi"
    }
  ]
}
```

Segments must have positive durations and be ordered by start time. Text is trimmed,
line endings are normalized, and blank segments are rejected. Speaker labels are
prefixed to the caption text when supplied. Overlapping segments are allowed because
two speakers may overlap.

## CLI

`studio-ai subtitles build --transcript transcript.json --config config.yaml`

The command validates the input and writes `subtitles.srt` to a new timestamped
folder under the configured output root. It never overwrites an existing output and
does not modify the transcript or source media.

## Not yet implemented

- Local or cloud ASR model/provider integration.
- Word-level timestamps, diarization, translation and confidence scoring.
- Premiere-native caption-track export or animated Text Engine graphics.
- Human review/edit UI for transcript correction.

The SRT file can be imported into Premiere Pro as a subtitle asset. This is a
separate import step and is not an automatic Premiere project modification.
