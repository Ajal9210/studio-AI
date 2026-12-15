# Subtitle readability checks

Studio AI includes a deterministic subtitle-quality analyzer in
`wedding_editor.core.subtitle_quality`.

It checks supplied transcript cues for:

- unusually high reading speed (characters per second);
- cues shorter or longer than the configured duration thresholds;
- too many lines or an overlong line;
- adjacent cues whose time ranges overlap.

The defaults are 20 characters/second, 700 ms minimum cue duration, 7 seconds
maximum cue duration, 42 characters per line, and two lines per cue. Callers can
override these thresholds for a language, platform, or editorial standard.

The analyzer returns warning records with stable issue codes and segment indexes.
It does not alter wording, split cues, shift timecodes, or delete overlaps.
Human review is still required. This is a deterministic quality check, not
speech recognition, translation, diarization, or Premiere-native caption export.

Example:

```python
from wedding_editor.core.subtitles import TranscriptDocument
from wedding_editor.core.subtitle_quality import analyze_subtitle_quality

transcript = TranscriptDocument.model_validate_json(
    open("transcript.json", encoding="utf-8").read()
)
report = analyze_subtitle_quality(transcript)
print(report.to_dict())
```
