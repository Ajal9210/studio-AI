# AI Core integration status (Studio AI 1.1.0)

## Entry point

The profile-driven local pipeline is exposed through:

- Python API: `wedding_editor.orchestration.run_profile_job`
- CLI: `studio-ai core-run --index <media_index.json> --profile <profile_id>`

The CLI creates a new output directory, stores a job checkpoint and AI Core report,
and reports stage progress. It never edits SOURCE media or an existing Premiere
project. It stops at `ready_for_review`.

## Registered deterministic adapters

| Module ID | Existing implementation used | Current status |
| --- | --- | --- |
| media_inventory | Validated media-index records and media model | Integrated |
| scene_detection | analysis.runner.run_scene_detection | Integrated |
| camera_sync | analysis.sync_runner.run_audio_sync | Integrated, optional by profile |
| quality_scoring | analysis.quality.score_documents | Integrated |
| creative_director | Creative profile rules and selected-shot report | Deterministic rules only |
| editing_engine | analysis.edl_builder.build_edl + analysis.xml_exporter.build_fcp7_xml | EDL and reviewable Premiere XML handoff generated in OUTPUT |
| audio_engine | Original-audio inventory and music-candidate planning | Planning only; no mix/master |
| quality_inspector | EDL/selection/source-policy checks + FCP7 XML parse validation | Integrated |

## Explicitly not yet integrated

These are not represented by placeholder adapters and must not be described as
complete:

- Model-backed semantic scene understanding and generative Creative Director.
- Automatic audio mixing, music beat analysis and final audio mastering.
- Speech transcription, subtitle generation and animated Text Engine.
- Motion Engine and motion-graphics generation.
- Automatic queuing of the AI Core XML artifact into the Premiere Bridge. The existing bridge still requires an explicit user-confirmed import action.
- Mapping the synchronized per-camera placements into the AI Core edit timeline; current XML is explicitly single-track and must not be treated as the final multicamera wedding timeline.
- Recovery/resume from a persisted checkpoint (checkpoint writing exists; resume
  execution and idempotent replay still require implementation and tests).
- End-to-end Windows/Premiere validation on the target editing PC.

The existing `studio-ai auto` workflow remains available separately. The AI Core
command now also creates `premiere/StudioAI_Timeline.xml` from its validated EDL.
The XML is checked for an FCP7 `xmeml` root and sequence. Important limitation:
this is currently a sequential single-track edit, not a synchronized multicamera
layout. The quality report records `multicamera_timeline_applied=false` and requires
human review. This prepares an import artifact but does not queue or apply it.

## Safety boundary

The AI Core pipeline reads indexed SOURCE media and writes only beneath its
assigned OUTPUT directory. Premiere import, project mutation, and rendering are
not invoked by this pipeline. Human review remains mandatory.

## Verification status

- GitHub Actions run #150 (commit `9707d9f`) was retried once.
- Both jobs terminated before any workflow step started; GitHub reported runner ID 0
  and empty step lists. Logs were unavailable.
- Therefore Python tests, Ruff, mypy and PowerShell parsing remain unverified. This
  is not evidence of a code failure, and it is not evidence of a passing build.
