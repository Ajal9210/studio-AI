# AI Core integration status (Studio AI 1.1.0)

## Entry point

The profile-driven local pipeline is exposed through:

- Python API: `wedding_editor.orchestration.run_profile_job`
- CLI: `studio-ai core-run --index <media_index.json> --profile <profile_id>`; resume with `--resume-checkpoint <checkpoint.json>`
- Desktop GUI: `AI Core: Sinxron multicamera timeline` button; it runs the same facade in a
  background worker and exposes the AI cut and synchronized source XML through separate
  Premiere handoff buttons.

The CLI creates a new output directory, stores a no-clobber checkpoint snapshot at each stage boundary and an AI Core report, and reports stage progress. A cancelled/interrupted job can resume from a checkpoint in the same output folder after identity and source checks. It never edits SOURCE media or an existing Premiere
project. It stops at `ready_for_review`.

## Registered deterministic adapters

| Module ID | Existing implementation used | Current status |
| --- | --- | --- |
| media_inventory | Validated media-index records and media model | Integrated |
| scene_detection | analysis.runner.run_scene_detection | Integrated |
| camera_sync | analysis.sync_runner.run_audio_sync | Integrated, optional by profile |
| quality_scoring | analysis.quality.score_documents | Integrated |
| creative_director | Creative profile rules and selected-shot report | Deterministic rules only |
| editing_engine | EDL builder + synchronized source timeline + quality-ranked camera cut + Timeline V3/FCP7 V3 serializer | Exports a quality-ranked AI cut with linked reference audio when supported, plus a synchronized source sequence; otherwise emits sequential review XML |
| audio_engine | Original-audio inventory, music-candidate planning, and linked reference-camera audio in the AI cut | Original audio is retained per cut when supported; no music mix/master |
| quality_inspector | EDL/selection/source-policy checks, both FCP7 XML parse checks, camera-track/cut validation, and audio coverage checks | Integrated |

## Explicitly not yet integrated

These are not represented by placeholder adapters and must not be described as
complete:

- Model-backed semantic scene understanding and generative Creative Director.
- Automatic audio mixing, music beat analysis and final audio mastering.
- Model-backed speech recognition (ASR), diarization, translation, and animated Text Engine.
- A deterministic transcript contract, SRT formatter, and subtitle readability analyzer are available through `studio-ai subtitles build`; the command writes `subtitles.srt` and `subtitle_quality.json`, accepts supplied text/timecodes, and is not ASR or an AI Core stage. The SRT formatter API also supports opt-in word-safe display-line wrapping; the immutable transcript is unchanged and the default output remains backward-compatible. The analyzer flags reading speed, cue duration, line length/count, and cue overlap without rewriting source text. Premiere-native caption timeline export remains unimplemented.
- Motion Engine and motion-graphics generation.
- Automatic queuing of the AI Core XML artifact into the Premiere Bridge. The existing bridge still requires an explicit user-confirmed import action.
- Semantic, story-aware camera-angle selection and generative editing. Current AI cut chooses
  among overlapping shots using deterministic visual-quality scores; it is not semantic AI.
- End-to-end Windows/Premiere validation on the target editing PC.

The existing `studio-ai auto` workflow remains available separately. In AI Core,
when the camera-sync module returns a verified `synchronized` report, the editing
adapter reuses the existing multicamera placement builder, converts its editable
project to Timeline V3, validates the media manifest and SOURCE paths, and writes
`premiere/StudioAI_Multicam_Source_Timeline.xml`. It then maps selected shots into
synchronized sequence time, compares overlapping camera candidates by the existing
visual-quality score, applies a continuity/minimum-shot pacing preference, and
writes `premiere/StudioAI_AI_Edit_Timeline.xml`. The quality inspector validates
both XMLs, requires multiple video tracks in the source sequence, and requires a
non-empty main-track cut. It also validates linked reference-camera audio
clips when available. `ai_edit_cut_applied=true` means the deterministic
quality-ranked cut was created, not that semantic AI story direction is complete.
The AI cut retains the reference camera's original audio per selected edit segment
when the stream has supported sample-rate, duration, and zero-start timing metadata.
If no supported reference audio stream exists, the cut remains video-only. Music
selection, beat analysis, dialogue cleanup, mixing, and mastering remain
unimplemented. When sync is unavailable or requires review, AI Core retains the
sequential single-track fallback. Neither path imports into or modifies the active
Premiere project.

## Safety boundary

The AI Core pipeline reads indexed SOURCE media and writes only beneath its
assigned OUTPUT directory. Premiere import, project mutation, and rendering are
not invoked by the AI Core worker. The GUI can queue either generated XML through the
loopback Bridge after a separate user action; the CEP panel still requires its own
explicit import confirmation for each sequence. Human review remains mandatory.

## Verification status

- Added `tests/unit/test_ai_core_multicam.py` to exercise the AI Core job path with
  synthetic two-camera media, a verified sync graph, Timeline V3 conversion, XML
  track assertions, and source-byte preservation.
- Added `tests/unit/test_multicam_editor.py` for sync-offset-to-source-frame mapping,
  quality ranking, pacing continuity, compact sequential cut construction, and rejection
  of negative/out-of-range source bounds or source/record duration mismatches in sync placements.
- The multicamera planner now validates every placed camera range against the indexed
  source duration and the sequence frame-rate conversion before selecting angles; normalized
  visual quality scores outside `[0, 1]` are rejected instead of silently ranked.
- Added GUI tests for AI Core approval, background worker result handling, and XML
  handoff reporting in `tests/unit/test_gui_window.py`.
- Added checkpoint recovery tests for completed-stage skipping, source-manifest mismatch rejection, warning-stage checkpoint safety and restoration of indexed media artifacts.
- AI Core now rechecks indexed source existence, containment, and available size/mtime/SHA-256 metadata before a new run and before checkpoint recovery.
- Added a split-recording regression test that verifies two independently synced
  reference-camera files provide continuous linked audio across adjacent AI video cuts.
- CLI and desktop AI Core reports now expose camera-switch count, original-audio inclusion,
  audio clip count, and reference-audio coverage ratio.
- The AI multicamera cut now maps the synchronized reference camera's original audio
  per selected video cut, including across independently synchronized split recordings.
  A source segment is used only when it fully covers the selected interval and has
  supported sample-rate, duration, and zero-start timing metadata. Unsupported audio
  is omitted and coverage is reported rather than guessed. The AI Core integration test
  asserts the audio track and clip in the generated Premiere XML.
- Existing `tests/unit/test_automation_multicam.py` already covers the underlying
  multicamera placement builder and V3 Premiere XML exporter.
- GitHub Actions runs #372, #375, #384 and #432 repeatedly terminated jobs before any workflow step started; GitHub reported runner ID 0 and empty step lists. Logs were unavailable, including after retries.
- Therefore Python tests, Ruff, mypy and Windows/Premiere parsing remain unverified.
  This is not evidence of a code failure, and it is not evidence of a passing build.


## Multicamera drift update

Windowed audio-clock drift diagnostics are integrated into the per-file synchronization runner. Pairwise recordings are sampled across their common time interval; a detected variable offset or unreliable local window blocks timeline-plan generation and returns `review_required`. Short overlaps are explicitly reported as `insufficient_data` and block timeline-plan generation, not falsely labelled stable. This is detection only: automatic drift correction/time-warp and a variable-speed Premiere representation remain unimplemented and must not be claimed as complete.


## Checkpoint recovery

- Each stage boundary publishes a unique, no-clobber checkpoint snapshot through SafeWriter.
- The checkpoint stores job/profile identity, original options, completed stage IDs, stage outcomes, media-index SHA-256 and protection-policy ID.
- `studio-ai core-run --resume-checkpoint <checkpoint.json>` resumes the same job in its existing OUTPUT folder.
- Recovery validates the same index digest and protection policy, verifies indexed SOURCE paths and any available size/mtime/SHA-256 baselines, then reconstructs completed in-memory artifacts from the job's existing output files.
- Completed, skipped and warning stages are treated as already executed and are not rerun. Failed/incomplete stages may be retried, but SafeWriter rejects collisions with partial prior outputs rather than overwriting them.
- Resume tests cover completed-stage skipping, manifest mismatch rejection and restoration of indexed media artifacts. Full Windows/CI execution remains a release gate.
