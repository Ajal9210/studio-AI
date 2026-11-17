# Wedding AI implementation phase

Status: WAI-1 contract and 20-stage scenario foundation implemented; semantic classifier, story planner integration, benchmark execution and Premiere validation pending
Product: Studio AI
Profile ID: `wedding_cinematic`
Scope: Wedding-specific creative intelligence on the shared Studio AI AI Core

## 1. Product intent

Wedding AI is the wedding-specialized creative profile of the shared Studio AI assistant. It is not a separate application or duplicated AI engine. It must understand the event story and produce an editable, explainable wedding-film timeline for Premiere Pro.

The previously approved 20-stage wedding montage scenario is a required creative reference for this phase. Its complete stage definitions must be transferred into versioned machine-readable profile/creative-plan rules before they are treated as executable behavior. A stage name or UI label alone is not implementation evidence.

## 2. Wedding story understanding

The profile must be able to organize available footage into evidence-backed event chapters, including where present:
- Venue, details and establishing shots.
- Bride and groom preparations, separately and together.
- Family, friends and guest arrivals.
- Portraits, couple moments and reactions.
- Ceremony, vows, rings and other key rituals.
- Speeches, blessings and emotional reactions.
- Reception, entrance, first dance and celebration.
- Closing moments and a coherent emotional ending.

This is a classification target, not a promise that every wedding contains every event. Missing, occluded or uncertain moments must be marked as missing/uncertain. The system must never invent a real event or claim that an unobserved moment occurred.

## 3. Wedding-specific creative behavior

- Build a chronological and emotionally coherent story from the footage actually available.
- Preserve important people, rituals, speeches and reactions; avoid over-selecting only visually attractive shots.
- Distinguish preparation, ceremony, portraits, reception and celebration chapters.
- Use multi-camera synchronization only when the evidence and confidence justify it.
- Preserve original speech and meaningful natural sound; music must not mask vows or important speeches.
- Apply profile-defined pacing and transitions only when the timeline/export path supports them.
- Prefer varied shot sizes and angles while avoiding repetitive or contradictory coverage.
- Record a reason and confidence for important shot-selection and ordering decisions.
- Keep the resulting timeline editable, multi-track and reviewable in Premiere.

## 4. Current repository baseline (verified by source inspection)

- `configs/creative_profiles.yaml` contains `wedding_cinematic` with 1920x1080, 25 fps, camera-sync configuration, 3.5-7 second shot preferences, dissolve intent, warm-cinematic look and wedding track roles.
- Shared scene detection exists in `src/wedding_editor/analysis/scene_detector.py`.
- Heuristic sharpness/exposure/contrast scoring exists in `src/wedding_editor/analysis/quality.py`.
- Deterministic edit decisions exist in `src/wedding_editor/analysis/edit_decisions.py`; current selection is score/eligibility/duration based and preserves source chronology.
- EDL construction exists in `src/wedding_editor/analysis/edl_builder.py`.
- Multicamera synchronization foundations exist in `audio_sync.py`, `multicam_sync.py`, `sync_map.py` and related tests.
- The existing Wedding profile settings are configuration, not proof of semantic wedding-event recognition, emotional story planning, beat-aware editing, speech-aware protection, applied transitions or color grading.

## 5. Implementation work packages

### WAI-1: Wedding event taxonomy and evidence contract
Define versioned event labels, sub-events, visual/audio evidence, confidence, time ranges, person/role uncertainty and unknown/other states. Keep identity inference conservative and avoid guessing who a person is from appearance alone.

### WAI-2: Event and moment classification
Create replaceable local-first model adapters for event/moment classification. Combine model evidence with deterministic metadata. Every classification must carry confidence and evidence references. Uncertain events go to review.

### WAI-3: Wedding story planner
Translate detected moments into a versioned wedding creative plan based on the approved 20-stage scenario. Support missing footage, optional chapters, different cultural/event sequences and user overrides without fabricating content.

### WAI-4: Wedding edit decision engine
Rank coverage, emotion/reaction, continuity, shot variety, audio significance and pacing. Preserve chronology where required and allow deliberate story intercuts only when the plan explains them. Generate auditable source in/out, track, order, transition intent and decision reason.

### WAI-5: Speech, music and multicamera behavior
Protect vows, speeches, blessings and important natural audio. Use sync maps only above validated confidence thresholds. Beat-aware music edits must not override speech or meaningful moments.

### WAI-6: Timeline, Premiere handoff and QC
Build editable tracks for main story, B-roll, original audio, voice, music, SFX, titles and overlays as appropriate. Validate timing, source references, track roles, gaps/overlaps, sync and unsupported effects. Premiere changes require explicit user confirmation.

### WAI-7: Wedding benchmark and acceptance
Build synthetic wedding-like fixtures with known event labels, shot order, camera offsets, speech/music sections and expected timeline decisions. Evaluate event classification precision/recall, important-moment coverage, shot variety, chronology, sync error, edit-decision quality and timeline validity. Do not use private customer wedding media in automated tests.

## 6. Safety and privacy requirements

- Original source media remains read-only and is never renamed, moved, overwritten, deleted or uploaded.
- Generated indexes, caches, plans, timelines and reports stay in the approved output/job workspace.
- No media bytes, thumbnails, local paths, filenames, transcripts or personal creative content are sent to Studio Cloud by default.
- All synthetic tests verify source hashes before and after.
- Ambiguous or low-confidence moments are surfaced rather than silently decided.
- No automatic import, save, overwrite or render in Premiere without the relevant explicit user action.

## 7. Acceptance gates

Wedding AI is not complete until:
1. The approved 20-stage wedding scenario is represented as a versioned, testable creative-plan contract.
2. Event taxonomy and evidence schema pass validation and uncertainty tests.
3. Synthetic event-classification benchmarks meet agreed per-class thresholds.
4. Story plans handle missing/optional chapters without fabricating footage.
5. Edit decisions protect significant speech and emotional reactions while meeting coverage/continuity criteria.
6. Multicamera synchronization meets measured error thresholds; low-confidence segments remain uncorrected.
7. Timeline output is editable and passes QC/round-trip tests in a supported Premiere installation.
8. Source immutability and metadata-only Cloud privacy tests pass.
9. All claims distinguish implemented, partial, planned and manually verified behavior.

## 8. First execution sequence

1. Recover and formalize the previously approved 20-stage wedding scenario.
2. Audit current profile schema, analysis contracts, sync benchmarks, timeline model and test fixtures.
3. Add the Wedding event taxonomy and versioned creative-plan schema.
4. Implement event classification behind a replaceable adapter.
5. Implement story planning and auditable edit decisions.
6. Integrate audio/speech protection and validated sync.
7. Generate the editable Premiere timeline and QC report.
8. Run synthetic benchmarks, then request a separately approved real-workstation test.

This phase does not change the product boundary: Premiere is the creative workspace, Desktop is the background helper, and complete activity/usage/payment reporting belongs in the website personal account.


## 9. Verified implementation progress (2026-11-17)

### Implemented in the beta branch
- `configs/wedding_montage_scenario.yaml`: the approved 20-stage Uzbek wedding montage scenario is represented as versioned machine-readable configuration, including separate interview/congratulation speech rules and source-protection defaults.
- `src/wedding_editor/wedding_scenario.py`: validates the exact 20-stage order and creates a review board without assigning shots to scenes prematurely.
- `src/wedding_editor/analysis/wedding_events.py`: defines versioned event labels, source-frame ranges, evidence references, confidence and explicit observed/uncertain/unknown states.
- `tests/unit/test_wedding_scenario_runtime.py` and `tests/unit/test_wedding_events.py`: add contract tests for ordering, evidence, uncertainty, duplicate IDs, media bounds and non-fabricated shot assignment.
- `src/wedding_editor/analysis/wedding_story_plan.py`: maps evidence-backed event observations to the 20-stage scenario; ambiguous generic labels and low-confidence events go to manual review, and final rendering remains disabled.
- `tests/unit/test_wedding_story_plan.py`: covers stage mapping, low-confidence review, unknown evidence references, duplicate event IDs, cross-media evidence rejection and frame-range overlap.

### Not yet implemented or verified
- A semantic video/audio classifier that assigns event labels to real footage.
- Speech recognition, speaker segmentation and subtitle timing connected to the Wedding pipeline.
- Story-planner decisions and wedding-aware EDL generation using the 20 stages.
- Measured multicamera sync and wedding benchmark results.
- End-to-end Premiere import and manual review on a supported workstation.

### CI status
GitHub Actions runs triggered by recent beta commits continue to report failures. The job-log endpoint currently returns a missing-log response and step summaries are empty, so the root cause cannot yet be attributed to Wedding code or runner/workflow setup. No test suite is claimed as passing until a green run is recorded.


### Next implementation slice
- Connect a real visual/audio inference provider to emit `WeddingEventsDocument` observations with frame-accurate evidence.
- Integrate `build_wedding_shot_index` with the analysis runner so every story-plan build receives the validated shot index by default.
- Add wedding-specific benchmark clips and human-reviewed ground truth before enabling automatic stage assignment beyond candidate status.


### Evidence-to-shot validation update (2026-11-17)
- `build_wedding_shot_index` now builds a unique shot lookup from validated `ShotsDocument` records.
- Story-plan generation can validate that each evidence shot belongs to the event's media asset and that the event's frame interval overlaps the referenced shot.
- Added regression tests for mismatched media, non-overlapping frame ranges and valid evidence overlap.
- The legacy ID-only validation remains available for compatibility; production integration must pass `shot_index` to activate the stronger checks.
- This remains validation of supplied classifier observations, not a visual/audio classifier. No model inference or automatic render has been added.
