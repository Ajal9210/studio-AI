# V3 Timeline Renderer — Architecture Proposal

**Status:** partially implemented. Immutable preflight, MAIN_VIDEO hard-cut filter-graph compilation, and a guarded V1 executor exist. A pinned synthetic FFmpeg render and a GUI-driven synthetic Auto Montage to RenderJob to MP4 to QC flow have passed. User media and Premiere remain untested.
**Date:** 2026-11-14
**Inputs:** TimelineV3 contract, B9 render presets, SourceReader, ProtectionPolicy, SafeWriter, pinned FFmpeg/FFprobe.

## 1. Goals

- Turn a validated immutable TimelineV3 into a deterministic FFmpeg render plan.
- Preserve the source media and Premiere project files byte-for-byte.
- Keep planning pure and separate from process execution.
- Use rational frame/sample timebases and explicit rounding rules.
- Reject unsupported timeline features before starting FFmpeg.
- Validate every completed output with FFprobe and the B9 QC contract.

## 2. Pipeline boundaries

1. **Preflight:** validate TimelineV3, profile/preset compatibility, required tracks, media references and supported effects.
2. **Resolve:** map media_id and source_stream_id to indexed source paths and stream indexes. Resolution must use the trusted media index, never arbitrary user-provided path strings embedded in the timeline.
3. **Plan:** build an immutable RenderPlan containing source inputs, filter graph, output arguments, expected duration/frame count and source digest expectations. This stage performs no I/O.
4. **Execute:** open verified pinned FFmpeg, invoke subprocess with an argument list and shell disabled, write only to a unique output path under E:\Wedding_Editor_Output.
5. **Verify:** FFprobe output, run B9 QC, compare source digests before/after, and mark the render complete only after all checks pass.
6. **Report:** persist a render receipt with timeline hash, preset ID, tool versions, output hash, QC result and warnings.

## 3. Timebase and determinism

- Sequence video timebase is sequence.fps_num / sequence.fps_den.
- Video source ranges are native source frames; audio source ranges are samples at source_sample_rate.
- Convert using fractions.Fraction. Do not use floating-point seconds to decide edit boundaries.
- Convert record frame positions to seconds only when serializing FFmpeg filter expressions.
- Use explicit rounding policy at the final frame/sample boundary and test one-frame edge cases.
- Keep output FPS constant and equal to the selected profile/sequence rational FPS.

## 4. V1 feature support matrix

| Timeline feature | V1 decision | Notes |
|---|---|---|
| MAIN_VIDEO hard cuts | Support | Ordered clips, no gaps, frame-accurate trim/concat |
| MAIN_VIDEO dissolve | Support after graph tests | Explicit overlap must match transition duration |
| Other transition kinds | Reject | whip_pan, zoom_blur, glitch, film_burn and fades need dedicated filter graphs |
| BROLL | Support after overlay tests | Track index defines deterministic stacking order; respect opacity and enabled |
| OVERLAY video | Support after overlay tests | Must have explicit media asset and bounded record interval |
| TITLE | Reject for now | TimelineV3 has no text payload/font/style model |
| ORIGINAL_AUDIO | Support | Linked to main video; never duplicate or drift from linked clip |
| VOICEOVER/MUSIC/SFX | Support after audio tests | Trim by source samples, place by record frames, gain/pan/fades, mix |
| ColorLook exposure/contrast/saturation | Limited support | Map only validated fields; temperature/tint and LUT require dedicated tested filters/assets |
| LUT asset ID | Reject until resolver exists | No arbitrary filesystem path or script loading |
| Speed changes | Reject | TimelineV3 currently validates speed=1.0 only |

Unsupported enabled features must produce a preflight error. They must not be silently ignored or rendered as if successful.

## 5. Filter graph strategy

- Create one input declaration per unique source asset and explicit stream mapping.
- Main video: trim source frame interval, reset timestamps, normalize source FPS, scale/crop/pad to target, then concatenate hard-cut segments or apply xfade for validated dissolve overlaps.
- B-roll/overlay: trim and normalize each segment, apply opacity, then overlay on the composed main stream using record-frame-derived enable intervals. Sort by track index and clip record start.
- Audio: atrim in source samples, asetpts, aresample to sequence sample rate, apply gain/pan and frame-derived fades, delay to record start, then amix with explicit duration and dropout policy.
- Original audio linked to video uses the linked clip's record interval and must not be added twice.
- All labels are generated internally from validated IDs; no user string is interpolated as an FFmpeg filter expression.
- Complex graph length and input count are bounded before execution.

## 6. Safety and failure policy

- SourceReader checks source digest before planning and after render. Any mismatch fails the job and raises a critical integrity report.
- Source paths are read-only inputs. Never pass them as output paths.
- ProtectionPolicy must approve every output path; SafeWriter/no-clobber semantics protect output creation.
- Use pinned FFmpeg and FFprobe verified handles. No shell=True, no cloud transfer, no untrusted executable lookup.
- Never overwrite, rename, move or delete original media or .prproj files.
- A failed/partial render remains an incomplete output artifact and must not receive a success receipt.
- A commit receipt is written only after output existence, nonzero size, FFprobe QC and source digest checks pass.

## 7. Render queue and progress

- RenderJob states: queued, preflight, rendering, verifying, completed, failed, cancelled.
- Progress is derived from FFmpeg progress output and expected total frame count, not guessed from elapsed time.
- Cancellation is cooperative and applies only to the child FFmpeg process started by the job.
- Retry creates a new unique output attempt; it never overwrites an earlier partial output.
- Queue concurrency defaults to one render until CPU/RAM/GPU resource policy is measured.

## 8. Testing strategy

- Pure planner unit tests use synthetic TimelineV3 fixtures and synthetic media manifests.
- Snapshot tests verify deterministic input ordering, filter labels and output arguments.
- Property tests cover frame/sample conversion, overlaps, transitions, fades and track stacking.
- Mocked executor tests verify no-shell invocation, cancellation state, progress parsing and failure receipts.
- FFprobe parser/QC tests cover missing streams, wrong codecs, dimensions, frame rate, duration, frame count, color tags and audio layout.
- Integration render tests must use generated synthetic color bars/tone fixtures, not user source media.
- Any test against user wedding/event footage or Premiere project requires separate explicit approval.

## 9. Implementation sequence

1. Define immutable RenderPlan, RenderInput and RenderJob models.
2. Implement trusted media resolver and preflight capability matrix.
3. Implement exact timebase conversion utilities.
4. Implement MAIN_VIDEO hard-cut graph.
5. Add dissolve graph and tests.
6. Add BROLL/OVERLAY compositor.
7. Add audio track graph and linked original audio rules.
8. Add validated ColorLook subset.
9. Implement the guarded executor and output commit receipt. (Implemented for silent MAIN_VIDEO hard cuts; mocked tests only.)
10. FFmpeg progress-pipe integration and cooperative child-process cancellation are implemented; GUI/queue wiring remains.
11. Run synthetic end-to-end render and FFprobe QC.
12. Only then request permission for a controlled real-media/Premiere validation.

## 10. Explicit non-goals for V1

No AI shot selection, speech transcription, beat detection, auto color grading, advanced transition effects, title typography engine, subtitle generation, cloud rendering or automatic modification of Premiere project files. These remain separate capabilities.

## 11. Implementation status - 2026-11-14

### Implemented (synthetic metadata and mocked executor tests only)

- src/wedding_editor/render/plan.py: immutable ResolvedMediaAsset, ResolvedAudioStream, RenderInput, RenderPlan, RenderJob, and RenderPreflightReport.
- Metadata-only preflight verifies profile/sequence geometry, enabled track roles, transition absence, media ID identity, source path form, SHA-256 format, source duration and rational FPS.
- V1 accepts exactly one enabled MAIN_VIDEO track and a contiguous, non-overlapping sequence of enabled MAIN_VIDEO hard-cut clips. Disabled clips do not inflate the planned output duration.
- src/wedding_editor/render/filtergraph.py: pure FFmpeg filter graph compiler for native-frame trimming, timestamp reset, profile normalization, and hard-cut concatenation.
- Stream selectors are restricted before interpolation; plan/preset mismatch, gaps, overlaps, invalid durations, and total-frame mismatch fail closed.
- src/wedding_editor/render/executor.py: pinned FFmpeg/FFprobe orchestration, explicit input mapping, shell=False via runtime_guard, output-root/no-clobber enforcement, pre/post source SHA-256 checks, FFprobe QC, output digest and success receipt.
- Executor rejects profile/FPS mismatch, existing output/receipt, unexpected audio, invalid output metadata and any source integrity change. Partial output is preserved without a success receipt.
- docs/render-plan-contract.md, docs/render-filtergraph-contract.md and docs/render-executor-contract.md define the current contracts.

### Not implemented

- Real FFmpeg render or synthetic lavfi end-to-end render; executor progress parsing, lifecycle and child-only cooperative cancellation are integrated and mocked-tested. Render queue and GUI integration remain unimplemented.
- Audio graph, B-roll, overlays, titles, transitions, color looks, subtitles and full timeline export.
- Real media render or Premiere validation.

### Verification

- tests/unit/test_render_plan.py, tests/unit/test_render_filtergraph.py, tests/unit/test_render_presets.py, tests/unit/test_render_executor.py and tests/unit/test_runtime_guard_progress.py use synthetic files/models and mocked tool runners/processes only.
- 79 focused render/progress tests passed. Full Ruff passed; mypy passed for 65 source files; the full test suite passed with 806 tests (GUI-window test excluded due to the GUI-session environment).
- No FFmpeg process was launched, no source media was opened, and no Premiere project was accessed.

## 12. Progress and cancellation integration - 2026-11-14

- `src/wedding_editor/render/progress.py` provides a thread-safe lifecycle state machine with queued, preflight, rendering, verifying and terminal transitions. `execute_render_job` records preflight, rendering, verifying, completed, failed and cancelled states.
- The default FFmpeg path uses `run_tool_with_progress`, a pinned verified executable and a dedicated `Popen` child with `shell=False`. Cooperative cancellation terminates, then after a bounded wait kills only that exact child process. It never searches for or terminates unrelated processes.
- Stdout progress and stderr diagnostics are drained concurrently to avoid pipe deadlocks. The parser handles frame, fps, speed, out_time_us, legacy out_time_ms and out_time clock fields; percentages are derived from expected frames/duration and capped at 99.9%.
- Parsed FFmpeg `progress=end` is not treated as successful completion. An optional callback receives parsed updates, and 100% is emitted only after FFprobe QC, source-integrity verification and successful receipt commit.
- `tests/unit/test_render_progress.py` and `tests/unit/test_runtime_guard_progress.py` cover lifecycle, parsing, dual-pipe draining and child-only cancellation. Executor tests cover callback completion and preflight cancellation.
- Render queue and GUI progress/cancel controls remain unimplemented. The executor is synchronous to its caller; progress is surfaced through the callback.
- No real FFmpeg/FFprobe process was launched, no user media was opened and no Premiere project was accessed for this stage.

- Validation after integration: 46 focused executor/progress/runtime-guard tests passed; repository-wide Ruff passed; mypy passed for 65 source files; full pytest passed with 806 tests when excluding `tests/unit/test_gui_window.py`.

## 13. AI EDL v2 to RenderJob adapter - 2026-11-14

- Added `src/wedding_editor/render/edl_adapter.py` and exported `build_render_job_from_edl` plus `RenderJobBuildReport` from the render package.
- The metadata-only adapter maps the current AI pipeline's EDL v2 clips into the supported V3 MAIN_VIDEO hard-cut timeline, resolves each media ID only through the supplied trusted media index, and builds the immutable RenderJob after existing preflight checks.
- The adapter rejects non-video items, secondary tracks, speed changes, transitions, empty EDLs, profile/timebase mismatches, unresolved or mismatched media identities, source FPS mismatch and invalid/colliding output paths. Unsupported content is never silently discarded.
- SHA-256 values are carried from the trusted index, not recomputed by the adapter. The existing executor remains responsible for pre/post-render source digest verification.
- Added `tests/unit/test_render_edl_adapter.py`: 10 synthetic metadata tests PASS. Added `docs/render-edl-adapter-contract.md`.
- The current EDL builder still emits quality-filtered shots in source-document order. This adapter does not add beat-aware planning, semantic selection, audio mixing, subtitles, transitions or color processing. The current executor still renders silent MAIN_VIDEO hard cuts only.
- No source media was opened, no source hash was computed by this adapter, and no FFmpeg/FFprobe or Premiere process was launched.


## 14. AI Auto Pipeline ? RenderJob integratsiyasi - 2026-11-14

- `run_auto_pipeline()` endi creative profile tanlanganda EDL yaratilishidan so?ng RenderJob preflight?ni avtomatik chaqiradi. `render_preset_id` orqali preset tanlanadi; default `h264_delivery`.
- Har bir EDL video manbasi `SourceReader.check()` orqali read-only SHA-256 bilan tekshiriladi. Agar media index?da avvaldan SHA-256 bo?lsa, u joriy manba digest?i bilan solishtiriladi; nomuvofiqlik pipeline?ni to?xtatadi.
- Trusted `ResolvedMediaAsset` obyektlari faqat tasdiqlangan source path, media ID, frame duration, FPS va tekshirilgan digest?dan yig?iladi. Adapterga shu metadata beriladi.
- Preflight muvaffaqiyatli bo?lsa, output papkasiga `render_job.json` va `render_job_report.json` yoziladi. Preflight blocker qaytarsa, `render_job_report.json` sabablarni qayd etadi, lekin yaroqsiz manifest yaratilmaydi.
- `auto_report.json` RenderJob tayyorligi, manifest yo?li, preset va audio cheklovini ko?rsatadi. Render ijrosi avtomatik boshlanmaydi; `execution=not_started`.
- Joriy executor V1 `-an` bilan ovozsiz MAIN_VIDEO hard-cut render qiladi. Premiere XML?dagi original audio va musiqa RenderJob V1 ichiga qo?shilmaydi; report buni `not_rendered_v1_silent_main_video_only` deb belgilaydi.
- Profil tanlanmagan legacy pipeline?da RenderJob yaratilmaydi va report `creative_profile_required_for_render_job` blockerini ko?rsatadi.
- `tests/unit/test_automation.py` synthetic media bilan pipeline?dan tayyor RenderJob manifestigacha bo?lgan integratsiyani tekshiradi. FFmpeg/FFprobe ishga tushirilmagan, haqiqiy user media yoki Premiere ochilmagan.


## 15. Original audio va musiqa miksini qo?llash - 2026-11-14

- RenderPlan endi original audio stream metadata, tashqi audio asset va timeline sample joylashuviga ega audio inputlarni saqlaydi.
- EDL adapter tanlangan har bir video klipning audio streamlarini aynan o?sha video input indeksidan oladi; source frame intervali sample intervaliga Fraction orqali aylantiriladi.
- Tanlangan musiqa alohida trusted input sifatida qo?shiladi. Standart musiqa gain?i -12 dB, original audio 0 dB.
- Filtergraph native sample trim, timestamp reset, 48 kHz resample, stereo format, gain/pan/fade, sequence sample delay, exact-length pad/trim, amix va 0.95 peak limiter?ni bajaradi.
- Executor external audio source?larni ham SHA-256 pre/post nazorat qiladi, `[aout]` ni map qiladi va FFprobe orqali AAC/48 kHz/stereo QC qiladi. Audio rejalashtirilmagan bo?lsa `-an` saqlanadi va kutilmagan audio rad etiladi.
- Voiceover/SFX, loudness normalization, ducking, sidechain, beat-aware music cuts va GUI gain/pan boshqaruvi hali yo?q.
- Original audio stream start offset 0 bo?lmasa yoki audio duration yetmasa, adapter taxmin qilmaydi va RenderJob?ni blocker bilan rad etadi.
- Hozircha faqat synthetic testlar; FFmpeg real yoki lavfi renderi va Premiere audio sinovi bajarilmadi.


## 16. GUI orqali tasdiqlangan RenderJob ijrosi - 2026-11-14

- AI Auto Montaj tugagach, `render_job.ready=true` va manifest OUTPUT ichida mavjud bo?lsa, GUI?da `Yakuniy videoni render qilish` tugmasi faollashadi. Yangi media indeksi tanlanganda eski manifest va Premiere XML havolalari bekor qilinadi.
- `gui_render.py` manifestni faqat OUTPUT papkasidan yuklaydi, RenderJob modelini qayta validatsiya qiladi, barcha video/audio manbalar SOURCE ekanini va output yo?li OUTPUT ichida ekanini tekshiradi. Symlink, mavjud natija fayli yoki receipt rad etiladi. Media kontenti manifest yuklash vaqtida ochilmaydi.
- FFmpeg faqat foydalanuvchi yakuniy render tasdiqlash oynasida `Yes` bosgandan keyin background worker?da ishga tushadi. Bekor qilish yoki tasdiqlamaslikda FFmpeg ishga tushmaydi.
- `gui_workers.run_render_job_worker` Tk thread?iga tegmaydi; progress va terminal natijalarni thread-safe queue orqali uzatadi. GUI progress bar, kadr/foiz, QC yakuni va natija faylini ko?rsatadi.
- Xatoda mavjud partial output avtomatik o?chirilmaydi; no-clobber sababli qayta yozish taklif qilinmaydi. Yangi urinish uchun yangi RenderJob/output papkasi kerak.
- Headless GUI service/worker tests: 43 passed. Haqiqiy FFmpeg render hali ishga tushirilmagan.


## 17. Birinchi haqiqiy synthetic FFmpeg render - 2026-11-14

- Pinned FFmpeg/FFprobe `9.0.2-essentials_build` binarlari VERSION.lock, hajm va SHA-256 bo?yicha tekshirildi.
- Faqat sun?iy MP4 video, sun?iy original-audio WAV va sun?iy musiqa WAV ishlatildi; foydalanuvchining SOURCE media fayllari ochilmadi.
- Dastlabki urinish `pan` koeffitsient ifodasi tartibidagi sintaksis xatosini aniqladi. Tuzatish: `c0=1.0*c0`, `c1=1.0*c1` ko?rinishidagi FFmpeg coefficient-first sintaksisi.
- Ikkinchi urinish FFprobe QC?da primaries/transfer metadata yetishmasligini ko?rsatdi. Video filtergraph?ga `setparams` orqali range/primaries/transfer/colorspace BT.709 metadata qo?shildi.
- Uchinchi urinish PASS: H.264 MP4, 1920x1080, 25 fps, 100 frames, 4.0 sec; AAC 48 kHz stereo; BT.709 primaries/transfer/colorspace va TV range.
- FFprobe QC PASS; 3 ta source SHA-256 renderdan oldin/keyin mos; output SHA-256 receipt bilan mos; receipt faqat barcha QC/integrity tekshiruvlaridan keyin yozildi. Audio alohida PCM WAV?ga dekodlandi: 48 kHz stereo, 4.0 s, RMS 4438.37, peak 6803; signal jim emas.
- Birinchi urinishda FFmpeg MP4 yaratishdan oldin to?xtadi, shu sabab 01 output papkasi bo?sh. Ikkinchi urinishdan qolgan 180,495 baytli partial MP4 02 papkasida saqlandi. Hech biri o?chirilmadi yoki ustidan yozilmadi; ikkala urinishda ham receipt yo?q.
- Batafsil dalillar: `docs/synthetic-render-validation-20261114.md`.


## 18. GUI synthetic end-to-end validation and rational FPS conversion - 2026-11-14

- A real Tk window was driven with synthetic-only source media. The GUI launched AI Auto Montage, generated the EDL and RenderJob manifest, enabled the final-render action, requested confirmation, ran the actual pinned FFmpeg executor, received progress, and reported the QC-complete MP4.
- The synthetic source was 8 seconds at 25 FPS with AAC original audio; a separate 8-second WAV music source was also indexed. The selected social_reels profile uses 30 FPS.
- The first GUI-driven render exposed a filter-graph bug: it compared native source-frame count directly with sequence-frame count. A valid 8-second source interval (200 frames at 25 FPS) maps to 240 sequence frames at 30 FPS, so equal integer frame counts are not required.
- compile_main_video_filtergraph now converts source-frame duration to the sequence timebase using Fraction and the same half-up rounding rule as the EDL builder. It rejects actual duration mismatches after conversion, not expected FPS conversion.
- Regression tests cover 25 to 30 FPS conversion and a genuinely incorrect converted duration. The subsequent successful render evidence is recorded in the audit log.
- Only the isolated synthetic SOURCE folder was read. Its source SHA-256 values were checked before and after; Premiere was not launched and no user media/project was accessed.


## 19. Confirmed GUI-driven synthetic render - 2026-11-14

The actual Tk GUI completed the full synthetic-only flow. Auto Montage generated a ready RenderJob, the user confirmation gates were exercised, the pinned FFmpeg executor rendered the 25 FPS source into a 30 FPS social_reels output, progress reached 100%, FFprobe QC passed, and the receipt SHA-256 matched the MP4. Output was H.264 1080x1920, 240 frames, 8.0 seconds, with AAC 48 kHz stereo. Source hashes were unchanged. Detailed evidence is in docs/gui-synthetic-e2e-validation-20261114.md. User media and Premiere remain untested.
