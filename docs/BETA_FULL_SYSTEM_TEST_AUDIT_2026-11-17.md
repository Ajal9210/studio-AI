# Studio AI beta va asosiy modullar: test/audit hisoboti

Sana: 2026-11-17
Tekshirilgan branch: `beta/windows-desktop-distribution`
Auditning dastlabki tekshiruv commit’i: `0f22f04fa4757c869601096796e2ae9c58682395`
Keyingi beta tuzatishlari tekshirilgan bosh commit: `9158a95a85c6cfb9cc37ebd24d417310d11cb512`
Taqqoslash: `main` branch beta uchun ajdod; beta `main`dan 502 commit oldinda va 0 commit ortda.

## Yakuniy holat

**Beta qabul sinovi hozircha PASS emas.** Ushbu tekshiruv GitHub repository, workflow konfiguratsiyalari, ilova manba kodi, paketlash konfiguratsiyasi va avvalgi test dalillarini qamrab olgan statik/integratsion auditdir. To‘liq avtomatlashtirilgan test natijasi olinmadi: 2026-11-17 dagi Cloud API, Web, Wedding AI va Windows desktop joblarida GitHub runner ajratilmagan (`runner_id=0`), bajarilgan qadamlar ro‘yxati bo‘sh, log arxivi mavjud emas. Wedding AI job qayta ishga tushirilganda ham shu holat takrorlangan. Shu sababli bu FAILED holatlarini test assertion xatosi deb tasniflash mumkin emas.

Mahalliy Windows qurilmada test bajarish ham ushbu sessiyada mavjud remote execution limitiga duch keldi. Premiere Pro, Media Encoder, real media va installer acceptance sinovlari bajarilgan deb ko‘rsatilmaydi.

## Tekshiruv dalillari

| Yo‘nalish | Tekshiruv | Natija |
|---|---|---|
| Branch/main | GitHub compare | main beta ichida; beta 496 commit oldinda |
| Cloud API | run 44006152781 | FAILED; runner ajratilmagan, 0 step |
| Web app | run 44006152799 | FAILED; runner ajratilmagan, 0 step |
| Web quality | run 44006152838 | FAILED; runner ajratilmagan, 0 step |
| Wedding AI | run 44006152979, attempt 2 | FAILED; runner ajratilmagan, 0 step |
| Windows desktop package | beta workflow mavjud, ammo joriy bosh commit uchun ishonchli yakuniy test dalili yo‘q | NOT VERIFIED |
| Premiere/Windows real acceptance | real Premiere va Media Encoder kerak | NOT RUN |

## Aniqlangan kamchiliklar

### P0: Beta testlari uchun CI runner muammosi
Bir nechta mustaqil workflow bir xil tarzda 1 soniya atrofida tugagan, `runner_id=0`, `runner_name` bo‘sh va `steps=[]`. Job loglari ham GitHub'dan olinmadi. Test muhitini tiklamasdan kodni PASS deb belgilash mumkin emas.

### P0: Cloud API ishga tushishiga DB konfiguratsiyasi to‘sqinlik qilmoqda
Oldingi Render tekshiruvida API xizmatida `DATABASE_URL` yo‘qligi qayd etilgan. `render.yaml` bu qiymatni dashboard orqali berishni talab qiladi (`sync: false`). Hozirgi sessiyada Render runtime qayta tekshirilmagan; shuning uchun bu bloklovchi qayta tekshirilishi kerak.

### P0: Desktop Cloud Worker ilova oqimiga ulanmagan
`src/wedding_editor/cloud/worker.py` o‘zini dormant worker deb ta’riflaydi. `src/wedding_editor/gui.py` heartbeat va login oqimlarini ishga tushiradi, ammo `DesktopCloudWorker` import qilmaydi va start qilmaydi. Natijada Cloud API task queue mavjud bo‘lsa ham Desktop queued tasklarni o‘zi olib, handlerga uzatib, natijani yakunlaydigan to‘liq faol worker oqimi yo‘q.

### P0: Wedding AI scenariysi Desktop asosiy oqimiga ulanmagan
`gui.py` ichida `load_wedding_scenario`, `build_wedding_story_plan` yoki `wedding_scenario` import/chaqiruvi yo‘q. 20 bosqichli YAML, event schema va story-plan modullari mavjud, ammo ular foydalanuvchi Desktop oqimidan ishga tushadigan Wedding AI funksiyasiga ulanmagan. Hozirgi holatni to‘liq avtomatik Wedding AI deb bo‘lmaydi.

### P1: Windows paketida Wedding AI YAML konfiguratsiyasi yo‘q edi (KOD TUZATILDI, BUILD TASDIQLANMAGAN)
`src/wedding_editor/wedding_scenario.py` canonical faylni `configs/wedding_montage_scenario.yaml` dan yuklaydi. `distribution/StudioAI.spec` dastlab bu faylni `datas` ro‘yxatiga qo‘shmagan edi. 2026-11-17 kuni YAML resursi PyInstaller spec'ga qo‘shildi, commit `9158a95a85c6cfb9cc37ebd24d417310d11cb512`. Windows package workflow yangi commitda ishga tushdi, lekin runner ajratilmagani sabab build bajarilmadi. Shu sababli tuzatish kiritilgan, ammo paket ichida fayl borligi hali build bilan tasdiqlanmagan.

### P1: Shaxsiy kabinetda to‘liq hisobot markazi yo‘q
`web/src/app/account/page.tsx` asosan auth, `/licenses/me`, feature tanlash va support oqimlarini ishlatadi. Task tarixi, ish vaqti, modul sarfi, oylik foydalanish hisoboti va haqiqiy to‘lovlar tarixi ko‘rinmaydi. `cloud-api/app/models/entities.py` da User, Subscription, FeatureEntitlement, LicenseEvent, Device, CloudTask, Audit, Support va ErrorReport modellari bor, ammo Payment/Invoice/Transaction modeli yo‘q. Demak, haqiqiy billing tarixini to‘liq ko‘rsatish uchun backend ham yetishmaydi.

### P1: Desktop mahsulot chegarasiga mos emas
Mahsulot talabi bo‘yicha Desktop kichik yordamchi agent bo‘lishi kerak; asosiy AI yordamchi Premiere panelda, to‘liq hisobotlar shaxsiy kabinetda bo‘ladi. Hozirgi `src/wedding_editor/gui.py` katta Tkinter montaj ish maydoni va bir nechta montaj/render boshqaruvlarini saqlab turibdi. Uni birdan o‘chirish mumkin emas: avval Premiere panel va helper o‘rtasidagi to‘liq ish oqimi real sinovdan o‘tishi kerak. Ammo hozirgi arxitektura talabga hali moslashtirilmagan.

### P1: Premiere integratsiyasi real muhitda tasdiqlanmagan
`premiere-extension/README.md` panelni Premiere Pro 2023 / host 23.x uchun ko‘rsatadi va CEP extensionni qo‘lda o‘rnatishni talab qiladi. Token kiritish/pairing, panel reconnect, real XML import, sequence track/clip parity, media relink va post-import QC haqiqiy Premiere ichida tekshirilmagan. Import foydalanuvchi tasdig‘ini talab qilishi xavfsizlik bo‘yicha to‘g‘ri, lekin E2E acceptance hali ochiq.

### P1: CI branch qamrovi to‘liq emas (TUZATILDI, natija kutilmoqda)
Dastlab bu uchta workflow beta branchni qamramas edi. 2026-11-17 kuni `.github/workflows/desktop-python-tests.yml`, `desktop-integration-tests.yml` va `desktop-cloud-connector-tests.yml` push/pull request triggerlariga beta branch qo‘shildi. Yangi runlar yaratildi, ammo hosted runner muammosi sabab ularning natijalari hali PASS emas.

### P2: AI montajning ijodiy funksiyalari to‘liq bajarilmagan
Avvalgi real-workstation test rejasida transition effect, color-look application, music beat-sync, Motion Design keyframe/shape/typography, camera sync drift va automatic timeline alignment ochiq cheklov sifatida qayd etilgan. Profil konfiguratsiyasida parametr borligi uning timeline yoki renderda amalda qo‘llanishini isbotlamaydi. Scene intelligence ham hozircha heuristic; semantik shaxs/harakat/tadbir klassifikatori sifatida tasdiqlanmagan.

## Keyingi test tartibi

1. GitHub hosted runner muammosini tiklash yoki boshqa CI runnerga o‘tish; workflow loglarini qayta olish.
2. Beta branchga Desktop Python, full integration va CEP workflow triggerlarini ulash.
3. To‘liq Python suite, Cloud API + PostgreSQL migration suite, Web type/lint/build, CEP JS tests va Windows package buildni aniq commitda bajarish.
4. Cloud Worker'ni GUI lifecycle bilan xavfsiz ulash; task lifecycle, lease expiry, retry, cancellation va metadata privacy E2E testlarini bajarish.
5. Wedding AI loader/story-plan'ni Desktop/Premiere panel oqimiga ulash va packaged resource testini qo‘shish.
6. Account report/payment data model + API + UI'ni yakunlash; faqat tasdiqlangan tranzaksiyalarni haqiqiy to‘lov sifatida ko‘rsatish.
7. Windows qurilmada installer, first-run, SOURCE/OUTPUT himoyasi, Bridge pairing va real Premiere import/QC sinovlarini alohida tasdiq bilan bajarish.
8. Barcha qabul mezonlari PASS yoki aniq hujjatlashtirilgan bloklovchi bo‘lmaguncha beta release, main merge va production deploy qilmaslik.

## Xavfsizlik va release chegaralari

- Original media o‘zgartirilmaydi va Cloud'ga yuklanmaydi.
- Paid AI provider, payment, production deployment yoki auto-update amallari bajarilmadi.
- `main` branchga merge qilinmadi.
- Render deploy bajarilmadi.
- Ushbu audit hisobotidir, to‘liq test PASS sertifikati emas.


## 2026-11-17 follow-up: CI qamrovini kengaytirish

Audit davomida aniqlangan branch trigger kamchiligi tuzatildi. Beta branch uchun quyidagi workflowlar endi avtomatik ishga tushadi:
- Desktop Python safety tests
- Full integration regression tests (Windows Python suite, Cloud API suite, CEP client test)
- Desktop Cloud Connector tests

Yangi runlar:
- Desktop Cloud Connector: 44007447945, FAILED; runner_id=0, 0 step.
- Desktop Python safety: 44007447934, bir job queued, Windows pinned-tool va Cloud API joblari FAILED; runner ajratilmagan holat kuzatilmoqda.
- Full integration: 44007442770, Cloud API va CEP joblari FAILED, Desktop job CANCELLED; barchasida runner_id=0. Keyingi commitlar orasidagi concurrency sabab ayrim runlar bekor bo‘lgan.
- Web/Cloud workflowlar ham yangi commitlarda qayta ishga tushdi va yana runner ajratilmasligi kuzatildi.

Branch trigger tuzatildi, ammo testlar hali bajarilmadi. Bir nechta mustaqil jobdagi `runner_id=0` va `steps=[]` muammosi koddagi assertion xatosi emas, GitHub hosted-runner infratuzilmasi/ishga tushirish muammosiga mos keladi. Buni GitHub Actions xizmatida runner normal ajratilgandan keyingina yakuniy tekshirish mumkin.

Yangi workflow triggerlarini qo‘shgan commitlar:
- `6b6b6a5d749b0c8f0fef860b8dfeb643833b2d08`
- `658376fad4bfc113910eeb54c44c928e1f4f8d90`
- `d36249bf396b2167c582bb03b16794eb7f88daec`


## 2026-11-17 follow-up: Windows paket resursi va qayta regression

PyInstaller `distribution/StudioAI.spec` ga `configs/wedding_montage_scenario.yaml` qo‘shildi. Bu Wedding AI loader kutadigan resursni portable build ichiga kiritadi. Commit: `9158a95a85c6cfb9cc37ebd24d417310d11cb512`.

Ushbu commitda 7 ta regression workflow qayta ishga tushdi:
- Windows desktop beta package: run 44007528234, FAILED, runner_id=0, 0 step.
- Full integration: run 44007528280, barcha 3 job FAILED, runner_id=0, 0 step.
- Desktop Python: run 44007528231, barcha 3 job FAILED, runner_id=0, 0 step.
- Desktop Cloud Connector: run 44007528366, FAILED, runner_id=0, 0 step.
- Web app: run 44007528178, FAILED, runner_id=0, 0 step.
- Web quality: run 44007528214, FAILED, runner_id=0, 0 step.
- Cloud API: run 44007528162, FAILED, runner_id=0, 0 step.

Barcha joblar bir necha soniyada runner ajratilmasdan tugagan. Bu natijalar source tests/build bajarilganini anglatmaydi; barcha test qatlamlari hozircha NOT VERIFIED.


## 2026-11-17 follow-up: beta branch deep-check and retry attempt 2

The repair branch was re-audited after the latest code and workflow changes.

### Code changes on `beta/fix-and-test`

- Cloud Connector URL, token, app-version, timeout and metadata validation hardened; local path leakage, non-finite JSON values and truncated-key collisions rejected.
- Desktop Cloud Worker metadata validation hardened for embedded local paths, file URIs, non-finite numbers and key collisions.
- Premiere Bridge credential-store validation hardened for token syntax, license identity, timestamp types and period/expiry consistency.
- Diagnostic Center now explicitly reports ten unverified integration gates: Bridge health, pairing, Cloud auth, Cloud worker, Premiere panel, synthetic project round-trip, Media Encoder export, Wedding AI Desktop flow, semantic classifier and updater rollback.
- Windows beta packaging workflow now triggers on the repair branch and its PR.
- `DEV_CHECKS.cmd` now includes Ruff, compileall, the full pytest suite and available strict typing checks.
- GUI first-run marker newline handling corrected.

These changes are source-level updates only. They are not represented as passing tests until the corresponding commands execute.

### CI retry evidence

The latest five workflows were retried (attempt 2) for commit `6e448b263de9cea708ed41ab585bd6826d96bf04`:
- Diagnostic Center: run 44040961066
- Windows beta package: run 44040961027
- Desktop Cloud Connector: run 44040960987
- Full integration: run 44040960970
- Desktop Python safety: run 44040960945

The retry again produced failed jobs with empty step lists. GitHub job-step queries returned `steps=[]`; the log-download endpoint returned BlobNotFound. Therefore the runner did not execute checkout, dependency installation, tests or packaging. This is an infrastructure/runner allocation failure, not a test assertion result. CI remains NOT VERIFIED.

### Live Cloud hosting check

- Supabase project `fydijdulvfcpdozscuuo` reports `ACTIVE_HEALTHY`, PostgreSQL 17.11.
- Nine migrations are present, through `revoke_direct_data_api_table_access`.
- All 14 public tables reported RLS enabled.
- Supabase security advisor reports 14 `rls_enabled_no_policy` informational findings. A read-only grants query showed no table grants to `anon` or `authenticated`; service_role retains backend access. These findings must be reviewed against the intended server-only data-access model before adding policies. Do not blindly add permissive policies.
- Render API service `srv-dbtmpcdckfvc738s4po0` is on branch `fix/closed-beta-deployment-readiness`, not this repair branch; auto-deploy is off.
- Its prior production startup log reports missing `DATABASE_URL`. Render's service configuration confirms the deployed branch and auto-deploy setting; no secret values were read or changed.
- The Supabase database is healthy, but the Render API has not been reconfigured to use its connection string. The database password/connection secret is not available in this audit context and must not be guessed or written into Git.

### Remaining blockers and boundaries

1. Provide the Supabase PostgreSQL connection URI privately through Render's Environment page (not chat or Git); use the documented `postgresql+psycopg://` scheme and SSL. Then confirm all required production variables in `docs/deployment/closed-beta.md`.
2. Decide whether the existing Render API should be moved to `beta/fix-and-test` or whether a separate preview service should be created. No branch switch or deployment was performed.
3. Restore a working GitHub Actions runner allocation; rerun the five workflows and require non-empty successful steps and the Windows installer artifacts.
4. Complete the dormant Desktop Cloud Worker integration and the Wedding AI Desktop workflow/classifier before claiming end-to-end product readiness.
5. Run the authorized Windows/Premiere/Media Encoder acceptance tests in `docs/REAL_TEST_REGISTER.md` and `docs/real-workstation-test-plan-2026-11-17.md`.

No production deploy, branch merge, database migration, RLS policy change, secret update, or real-media test was performed during this follow-up.


## 2026-11-17 follow-up: Premiere Bridge HTTP and receipt safety

### Source fixes committed

- Commit `aeb9d012f6e0d554a7c4cc2a02a3465f91457698`: strict decimal Content-Length validation, exact request-body length checks, rejection of non-standard JSON NaN/Infinity constants, finite JSON response encoding, and protection of receipts while confirmation is in flight.
- Commit `9824e20c1c88ff866454f1d1a9c3eaec0e1abbe7`: regression tests for non-finite JSON, malformed Content-Length variants, and truncated request bodies.
- Commit `8598f73d1f0b36e946b1e89651a47b1fa063298b`: corrected raw HTTP CRLF framing in socket-level regression tests.

### Validation evidence

- The current head is `8598f73d1f0b36e946b1e89651a47b1fa063298b`.
- Five push workflows and five pull-request workflows were created for this head.
- All sampled jobs report `runner_id=0`, empty step arrays, and failure before checkout or test execution. No source-level PASS can be inferred.
- Desktop Commander devices are currently offline, so no workstation-side Python, Windows packaging, Premiere Pro, or Media Encoder validation could be run.
- The new regression tests are committed but remain NOT VERIFIED until a runner actually executes them.

### Integration boundary confirmed

- GUI starts the local Premiere Bridge only after a single SOURCE root is selected or configured and exposes pairing token through the UI.
- Cloud heartbeat and capability registration are wired into GUI lifecycle.
- `DesktopCloudWorker` remains deliberately dormant: GUI does not instantiate it, and the repository has no production task-handler registry wired to safe local operations. Do not enable task claiming until concrete, consent-aware handlers and cancellation/retry behavior are implemented and tested.
- Wedding AI semantic scene assignment remains pending; the story plan does not invent scene labels.
- No Render branch switch, environment-secret update, production deploy, PR merge, or EXE replacement was performed.

### Current decision

`HOLD`. The repair branch contains source-level fixes and regression coverage, but tests, Windows packaging, Adobe round-trip, Cloud worker execution, and Wedding AI end-to-end flow remain unverified or unimplemented.


## 2026-11-17: beta distribution cancelled; real validation is now the only track

Per user direction, beta distribution is paused in favor of real end-to-end testing.

### Distribution actions

- PR #22 (beta fixes and validation) closed without merge. Its code remains preserved in `beta/fix-and-test`.
- PR #23 (beta package version 0.0.1.1) closed without merge.
- PR #16 (closed-beta invite gate) closed without merge; no invite-only beta rollout is authorized.
- Created `work/real-workstation-validation` from the preserved repair branch.
- Windows package workflow was changed on the real-validation branch to manual-only (`workflow_dispatch`). Push and pull-request triggers were removed, so beta branches no longer auto-build installers.
- The manual package workflow is named "Windows desktop real-test candidate build"; artifact names no longer say Beta.
- No branch was deleted, no tag/release was deleted, and no production or existing installed version was changed. Source history remains recoverable.

### Real testing is now the release gate

Do not create, publish, or distribute any installer until the real workstation acceptance matrix is completed. Required test areas include:
1. Windows environment, FFmpeg/FFprobe integrity and SOURCE/OUTPUT isolation.
2. Desktop startup, diagnostics, GUI AI Core review checkpoint and cancellation.
3. Premiere Pro 23.6 CEP pairing, Bridge health, XML import and timeline parity in a disposable project.
4. Media Encoder 23.6 synthetic export and output QC.
5. Cloud authentication, device pairing, task lease/heartbeat, worker handlers, completion/failure, cancellation and privacy boundaries.
6. Wedding AI Desktop workflow and semantic scene-classification evidence.
7. Signed updater verification, interrupted update recovery and rollback.
8. Full regression suite and a signed/hash-verified Windows installer.

Each test must record exact app/build commit, environment, steps, expected result, actual result, logs/evidence, and PASS/FAIL/BLOCKED. Real media remains opt-in; start with generated/synthetic media. Original media is read-only and must never be uploaded.

### Current real-test blocker

Desktop Commander reports all registered devices offline, so remote inspection is unavailable. Remote access is not a release prerequisite: the user will run the delivered installer locally and report observed results. No Windows test, Premiere launch, Media Encoder export, installer build, or real E2E acceptance is claimed until corresponding evidence exists.

### Current release decision

`HOLD`. Beta distribution is cancelled. Production release is not authorized. Continue only on `work/real-workstation-validation` with real-test evidence as the acceptance criterion.


## Follow-up source audit: 2026-11-17

Additional source-level findings and repairs on `work/real-workstation-validation`:

- Admin inventory requests now ignore stale responses after filter/page changes, preventing older network responses from overwriting newer table data.
- Admin inventory tables now show loading/error states instead of silently retaining stale rows, and empty/error rows use the correct table column span.
- Inno Setup now stores the language actually selected in its language dialog. Previously the installer always wrote Uzbek, even if English or Russian had been selected.
- Two desktop-diagnostics API tests in `cloud-api/tests/test_support_api.py` were located below the `unittest.main()` guard and were therefore not discovered during normal test imports. The guard was moved to the end of the file so those tests are discoverable.

## Remaining build and verification blockers

- The Windows package workflow is intentionally manual-only. No workflow run or downloadable artifact is currently available for the latest validation commit.
- The connected GitHub actions interface does not expose a workflow-dispatch operation. The latest workflow-run lookup for the packaging commit returned no PR-triggered runs; this does not prove a build.
- Source changes above are committed, but TypeScript/ESLint/Next production build, Python regression suite, Inno Setup compilation, PyInstaller packaging, installer launch, Premiere Pro/Media Encoder E2E and cloud production health checks remain unexecuted.
- Website AI tools, AI cost ledger/provider configuration and several system-health signals remain explicitly unconnected or informational. Do not label them production-ready.
- Keep release decision at `HOLD` until the build artifact is produced and verified, automated checks pass, and user-led Windows acceptance evidence is recorded.


## CI failure root-cause investigation: 2026-11-17

### Evidence

- The parent commit `f3a52856d455ce019fcde009f1377ef0ba4eed7a`, before the dedicated real-test push-trigger changes, already showed 9 GitHub Actions checks concluding `failure` within roughly 1-2 seconds of starting.
- The later real-test commit showed the same pattern across Ubuntu and Windows jobs: jobs started and failed within seconds, with no recorded steps.
- GitHub's job-step endpoint returned an empty step list for representative jobs. The job-log endpoint returned `BlobNotFound`, so there is no runner output, Python traceback, Node error, or build log to diagnose.
- The failures therefore predate the latest branch-trigger changes. Those changes caused a fresh set of workflows to be scheduled, but they did not introduce the original runner-start failure.
- The same Cloud API test suite was defined in both `cloud-api-tests.yml` and as a duplicate `cloud-api-tests` job in `desktop-python-tests.yml`. The duplicate job was removed from `desktop-python-tests.yml` to reduce duplicate execution and misleading failure counts.

### Root-cause assessment

**Confirmed:** failure occurs before any workflow step is recorded; this is not evidence of a failing application test. The failure is present on the parent commit and across different runner OS labels.

**Not yet confirmed:** the exact GitHub-side reason. Plausible causes include Actions being restricted/disabled for the private repository or owner, account billing/spending-limit or included-minute restrictions, or GitHub-hosted runner allocation/service trouble. The connected GitHub interface cannot read repository Actions permissions, account billing state, or runner diagnostics, and no job logs exist. It would be inaccurate to claim one of these as the confirmed cause.

### Required external check

In GitHub, inspect:
1. Repository `Settings → Actions → General`: confirm Actions are enabled and permitted for this private repository.
2. Owner account `Settings → Billing & Licensing → Usage`: inspect Actions minutes/budget/spending limit and any billing hold.
3. GitHub Status: check Actions / hosted runners incident history for the failure window.

After confirming these settings, rerun one small Ubuntu workflow first. If it reaches Checkout and records steps, then run the full matrix and Windows package build. Do not infer application test failures from a runner that never starts.

### Corrective action

- Removed the duplicate Cloud API test job from `desktop-python-tests.yml`.
- Keep the real-test branch isolated; do not merge to production or deploy Supabase/Render while runner-level CI is unresolved.
- Release decision remains `HOLD`; no EXE/ZIP artifact has been verified.

## 2026-11-17 follow-up: kod darajasidagi tuzatishlar (test natijasi hali olinmagan)

Foydalanuvchi talabi bo‘yicha release/acceptance tekshiruvlari keyinga surildi; avval aniqlangan ichki kamchiliklar tuzatilmoqda.

### CI takroriy ishlarini qisqartirish
- `.github/workflows/desktop-python-tests.yml` ichidagi takroriy Cloud API job avval olib tashlangan.
- `.github/workflows/desktop-integration-tests.yml` ichidagi takroriy Cloud API job ham olib tashlandi. Cloud API uchun PostgreSQL migratsiyalarini ham tekshiradigan mustaqil `cloud-api-tests.yml` saqlanadi.
- `.github/workflows/web-checks.yml` real-sinov branchida alohida trigger olmaydi; web lint/type/build uchun `web-quality.yml` yagona branch-trigger workflow bo‘lib qoladi.
- GitHub Actions hosted runner muammosi sabab ushbu workflow o‘zgarishlari bajarilganini hali tasdiqlab bo‘lmaydi.

### Cloud task metadata xavfsizligi
- `cloud-api/app/api/tasks.py` metadata tekshiruvi chuqurlik, obyekt/list hajmi, kalit va matn uzunligi, JSON-compatible turlar va finite sonlar bilan chegaralandi.
- NaN va Infinity qiymatlari qat'iy rad etiladi; JSON serializatsiyasi `allow_nan=False` bilan bajariladi.
- Task input va result uchun 64 KB limit bir xil qo‘llanadi.
- `cloud-api/tests/test_task_safety.py` ga NaN/Infinity, haddan tashqari nesting, katta list/matn va task result NaN holatlari uchun regressiya testlari qo‘shildi.

**Holat:** kod va test fayllari branchga yozildi. CI runnerlar jobni ishga tushirmagani sabab testlar hali PASS deb belgilanmagan. Bu follow-up real kod tuzatishi, lekin to‘liq tizimdagi qolgan P0/P1 funksional integratsiyalar (Desktop Cloud Worker, Wedding AI desktop oqimi, Cloud API production DB konfiguratsiyasi, account billing/reporting va real Premiere acceptance) hali ochiq.


## 2026-11-17 follow-up: real-product validation restarted

The dedicated branch now runs only the broad validation layers needed for a production candidate:
- Full desktop + Cloud API + CEP integration workflow
- Windows full Python suite + FFmpeg verification + PyInstaller + Inno Setup candidate build
- Web TypeScript + ESLint + production build

The three workflows were triggered on commit `22d3676c5867ba016ff15dc1d1850f179c108329`:
- Full integration: run 44091267127
- Windows real-test candidate: run 44091267144
- Web quality: run 44091267407

All three were marked FAILED before any step ran. Their jobs have no step summaries/logs (`steps=null`), matching the previously observed GitHub runner-allocation failure. Therefore no code test, web build, Windows package build, or installer build was actually executed. This is an infrastructure BLOCKED result, not a code-test failure and not a PASS.

### Additional integration correction

The Desktop Cloud Connector previously advertised `media-analysis`, `audio-analysis`, `xml-export` and `render-planning` as Cloud-executable device capabilities even though the GUI does not start a Cloud worker and has no registered task handlers. This could make server-side routing believe the device can execute queued work when it cannot. The connector now advertises no Cloud task capabilities until a real worker is active; it advertises only `premiere-bridge` while that local Bridge is running. Regression expectations were updated. Commits:
- `a8704c3af9de1dd63e245593815cb39f3b7c23e7`
- `d845fbcc5a0ecd244b20361b519f2e02ffeac1bd`

### Current release decision

**NOT PRODUCTION READY.** Remaining product-level blockers include the missing Desktop Cloud Worker handlers/lifecycle, Wedding AI classifier and Desktop/Premiere workflow, web Studio workspace AI service integration, billing/payment history model, verified production Cloud API database configuration, and real Premiere/Media Encoder acceptance. No production deployment, main merge, or customer release is authorized by this audit.
