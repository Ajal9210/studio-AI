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
| editing_engine | analysis.edl_builder.build_edl | Integrated |
| audio_engine | Original-audio inventory and music-candidate planning | Planning only; no mix/master |
| quality_inspector | Output/EDL/selection/safety checks | Integrated |

## Explicitly not yet integrated

These are not represented by placeholder adapters and must not be described as
complete:

- Model-backed semantic scene understanding and generative Creative Director.
- Automatic audio mixing, music beat analysis and final audio mastering.
- Speech transcription, subtitle generation and animated Text Engine.
- Motion Engine and motion-graphics generation.
- Premiere Bridge import/application from the AI Core job result.
- Recovery/resume from a persisted checkpoint (checkpoint writing exists; resume
  execution and idempotent replay still require implementation and tests).
- End-to-end Windows/Premiere validation on the target editing PC.

The existing `studio-ai auto` workflow remains available separately and currently
generates its established Premiere XML package. The new AI Core command currently
produces a validated EDL and review artifacts; it does not claim to replace that
full XML workflow yet.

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
