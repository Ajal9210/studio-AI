# AI EDITOR — TO‘LIQ TEXNIK AUDIT HISOBOTI

> **Tarixiy audit:** ushbu hisobot 2026-11-14 dagi kod holatini qayd etadi. Undagi test soni, profil soni, modul holati va xatolar keyingi commitlardan so‘ng eskirgan bo‘lishi mumkin. Uni joriy release dalili sifatida ishlatmang. 2026-12-14 dagi amaldagi multicamera/release holati docs/STUDIO_AI_REQUIRED_ARCHITECTURE_UPDATES.md va PR #30 da yuritiladi.

**Obyekt:** `D:\Projects\wedding-ai-editor`
**Sana:** 2026-11-14
**Rejim:** faqat o‘qish (read-only audit). Kod o‘zgartirilmadi, fayl o‘chirilmadi/ko‘chirilmadi, media tahlil qilinmadi, `F:\Transfer_Abdulloh` ochilmadi, Premiere Pro va boshqa jarayonlarga tegilmadi, internetga hech qanday fayl yuborilmadi.
**Til siyosati:** `.agents/rules/SAFETY.md` bo‘yicha hisobot o‘zbek tilida.
**PASS qoidasi:** `PASS` faqat bevosita ishga tushirib yoki o‘qib tasdiqlangan faktlarga qo‘yildi. Hujjatdagi da’volar alohida belgilandi. Tekshirilmagan narsa `NOT VERIFIED` deb yozildi.

---

## Mundarija

0. [Boshqaruv xulosasi](#0-boshqaruv-xulosasi)
1. [Audit metodikasi va dalillar](#1-audit-metodikasi-va-dalillar)
2. [Inventar](#2-inventar-hajm)
3. [Modul 1 — Papka va modul tuzilmasi](#3-modul-1--papka-va-modul-tuzilmasi)
4. [Modul 2 — GUI](#4-modul-2--gui)
5. [Modul 3 — Premiere CEP ko‘prigi](#5-modul-3--premiere-cep-ko‘prigi)
6. [Modul 4 — XML / EDL timeline](#6-modul-4--xml--edl-timeline)
7. [Modul 5 — AI media tahlili](#7-modul-5--ai-media-tahlili)
8. [Modul 6 — Yettita kreativ profil](#8-modul-6--yettita-kreativ-profil)
9. [Modul 7 — Render va eksport](#9-modul-7--render-va-eksport)
10. [Modul 8 — Litsenziya va obuna](#10-modul-8--litsenziya-va-obuna)
11. [Modul 9 — Admin panel](#11-modul-9--admin-panel-backend--ui)
12. [Modul 10 — Updater va xavfsizlik](#12-modul-10--updater-va-xavfsizlik)
13. [Modul 11 — Testlar](#13-modul-11--testlar)
14. [Ish taqsimoti: A / B / C](#14-ish-taqsimoti-a--b--c)
15. [Topilgan muammolar](#15-topilgan-muammolar-ustuvorlik-bilan)
16. [Tavsiya etilgan ish tartibi](#16-tavsiya-etilgan-ish-tartibi)
17. [Birinchi mustaqil vazifa](#17-birinchi-mustaqil-vazifa-a)

---

## 0. Boshqaruv xulosasi

| # | Darvoza | Natija | Holat |
|---|---------|--------|-------|
| 1 | `pytest -q` | **432 passed**, 13.63 s | PASS |
| 2 | Coverage (`fail_under = 85`) | **70.41 %** | **FAIL** |
| 3 | `ruff check src tests backend` | **2 xato** | **FAIL** |
| 4 | `mypy src backend` (strict) | **2 xato** | **FAIL** |
| 5 | `backend/` coverage | umuman o‘lchanmagan | **NOT MEASURED** |
| 6 | Premiere CEP paneli real Premiere’da | hech qachon o‘rnatilmagan/sinalmagan (README) | **NOT VERIFIED / FAIL** |
| 7 | Admin panel | mavjud emas (0 %) | **NOT IMPLEMENTED** |
| 8 | Litsenziya/obuna ilovaga ulanganmi | yo‘q — faqat kutubxona + testlar | **NOT WIRED** |
| 9 | Updater: o‘rnatish/rollback | dizayn bo‘yicha yo‘q (faqat verify + stage) | **INCOMPLETE** |
| 10 | Timeline render (ko‘p klipli eksport) | mavjud emas (faqat ≤60 s bitta klip preview) | **NOT IMPLEMENTED** |
| 11 | Premiere’ga import qilingan ketma-ketlik ovozi | kliplarda audio yo‘q, faqat musiqa treki | **DEFECT** |

**Bir jumlada:** poydevor (xavfsizlik, siyosat, SHA-256 nazorati, audit zanjiri, loopback ko‘prik) kuchli va sinovdan o‘tgan, lekin **mahsulot darvozasi yopiq**: sifat darvozasi yiqilgan, Premiere integratsiyasi real muhitda sinalmagan, litsenziya/admin/updater amalda mavjud emas, “AI” esa evristikadan iborat.

---

## 1. Audit metodikasi va dalillar

O‘qilgan: `README.md`, `docs/00_baseline.md`, `docs/01_backup.md`, `docs/product-requirements.md`, `docs/licensing-contract.md`, `docs/updater-contract.md`, `.agents/rules/SAFETY.md`, `pyproject.toml`, `src/wedding_editor/**` (42 fayl), `backend/**` (7 fayl), `premiere-extension/**` (6 fayl), `configs/*.yaml`, `tests/**` (tanlab, 28 fayl).

Ishga tushirilgan buyruqlar va aniq natijalar:

```text
pytest -q                            -> 432 passed in 13.63s
pytest --cov (COVERAGE_FILE=%TEMP%)  -> TOTAL 70.41%  REQUIRED 85%  -> FAIL
ruff check src tests backend         -> 2 errors
mypy src backend                     -> 2 errors
```

Lint/type xatolari:

- `ruff`: `src/wedding_editor/core/pinned_tools.py:65` → **N801**; `tests/test_v4_pinned_hash.py:215` → **SIM117**
- `mypy`: `src/wedding_editor/core/pinned_tools.py:250` va `:256` → **arg-type**

Coverage (fayl bo‘yicha, muhimlari):

| Fayl | Coverage |
|------|----------|
| `gui.py` | **23 %** |
| `analysis/runner.py` | **18 %** |
| `analysis/sync_runner.py` | **15 %** |
| `analysis/quality.py` | 36 % |
| `core/runtime_guard.py` | 61 % |
| `cli.py` | 65 % |
| `updater/verifier.py` | 71 % |
| `premiere_bridge.py` | 75 % |
| `licensing/verifier.py` | 79 % |
| `backend/**` | **o‘lchanmagan** |

`COVERAGE_FILE` `%TEMP%` ga yo‘naltirildi — loyihaga `.coverage` yozilmadi. Audit iz qoldirmadi.

---

## 2. Inventar (hajm)

| Papka | Fayl | Satr |
|-------|-----:|-----:|
| `src/wedding_editor` | 42 | 7 431 |
| `tests` | 28 | 5 112 |
| `backend` | 7 | 656 |
| `docs` | 5 | 666 |
| `configs` | 4 | 252 |
| `premiere-extension` | 6 | 220 |
| `.agents` | 1 | 56 |
| `tools` | 1 | 16 |
| ildiz fayllari | 5 | 1 417 |
| **Manba jami** | | **≈ 15 826** |
| `.hypothesis` (artefakt) | 121 | 1 073 |
| `.pytest-tmp` (artefakt) | 188 | 780 |

Eslatma: `.hypothesis/` va `.pytest-tmp/` — test artefaktlari, manba emas; ular tozalanishi kerak (gigiena, P2).

`src` tarkibi:

- `core/` — 14 modul: `config, models, policy, paths, safe_io, source_reader, runtime_guard, ingest, manifest, pinned_tools, logging, errors, creative_profiles, audit`
- `analysis/` — 12 modul: `runner, sync_runner, audio_sync, quality, edit_decisions, edl_builder, xml_exporter, shots_io, media_model, timebase, scene_params, scene_detector`
- `licensing/`, `updater/`
- `gui.py` (1 265), `cli.py`, `doctor.py`, `automation.py`, `premiere_bridge.py`

**Yo‘q modullar:** `render/`, `admin/`, `api/`, `web/`, `telemetry/`, `installer/`.

---

## 3. Modul 1 — Papka va modul tuzilmasi

**Fayllar:** yuqoridagi inventar.

**Hozirgi imkoniyatlar (PASS):**

- Qatlamlar ajratilgan: `core` (siyosat/IO/xavfsizlik) → `analysis` (tahlil/plan) → `licensing`/`updater` (kontraktlar) → `backend` (server primitivlari). Bu to‘g‘ri yo‘nalish.
- Barcha kontraktlar pydantic `extra="forbid"` bilan qat’iy validatsiya qilinadi.
- Har bir modul uchun alohida test fayli bor (28 test fayli).

**Buzilgan / tugallanmagan:**

- `docs/00_baseline.md` **eskirgan va chalg‘ituvchi**: unda “221 test / 87.17 % coverage / ruff+mypy toza” deb yozilgan. Haqiqat: **432 test / 70.41 % / 2 ruff + 2 mypy xatosi**.
- `configs/styles.yaml` va `configs/weights.yaml` **hech qayerda yuklanmaydi** (kodda 0 ta murojaat) — o‘lik konfiguratsiya.
- `pyproject.toml` da `PySide6` va `pytest-qt` bor, `doctor._REQUIRED_MODULES` esa `PySide6` ni **majburiy** deb tekshiradi — lekin GUI **tkinter** da yozilgan. Ya’ni keraksiz og‘ir bog‘liqlik + noto‘g‘ri diagnostika.
- `configs/local.yaml` ichida **real mijoz yo‘li** `F:\Transfer_Abdulloh` va ishlab chiqarish chiqish yo‘li saqlanadi — maxfiylik riski (bu papka audit davomida ochilmadi).

**Yetishmayotgan:** `render`, `admin`, `api` modullari; bitta joyda turgan “mahsulot sathidagi” orkestratsiya qatlami.

**Test:** tuzilma testlar bilan qoplangan, lekin arxitektura invariantlari (masalan, “har bir modul faqat ruxsat etilgan qatlamga bog‘lanadi”) uchun import-grafo testi yo‘q.

**Mustaqil ishlash (OpenCode):** **A** — to‘liq. O‘lik konfiguratsiyalarni olib tashlash, PySide6/tkinter qarorini hujjatlashtirish, baseline’ni yangilash, artefaktlarni tozalash — hammasi xavfsiz va yakka bajariladi. Faqat PySide6’ga **ko‘chish** qarori C (mahsulot qarori).

**Bog‘liqlik:** barcha modullar.

---

## 4. Modul 2 — GUI

**Fayllar:** `src/wedding_editor/gui.py` (1 265 satr, yagona fayl), `cli.py` (`gui` buyrug‘i), `doctor.py`.

**Hozirgi imkoniyatlar (PASS):**

- Loyiha yaratish/ochish, media indekslash, “AI montaj” ishga tushirish, eksportlar ko‘rinishi, bitta videoni tashqi pleyerda ochish.
- 7 ta profildan tanlash (Combobox), tanlangan profil `project_type` bilan mosligi tekshiriladi (`gui.py:58–63`).
- “Sinov videosini yaratish” — bitta klipdan ≤60 s preview (`render_single_clip_preview`).
- Pastki panelda “ASL MEDIA: FAQAT O‘QISH” ogohlantirishi.

**Buzilgan / tugallanmagan:**

- **Matn buzilishi (mojibake)**: 9 joyda emoji/apostrof `?` ga aylangan — `gui.py:521, 542, 543, 544, 545, 577, 592, 650, 663, 668, 731` (masalan `"? LOCAL MODE"`, `"Videoni ko?rish"`, `"Faqat JSON metadata o?qiladi."`). Sabab: fayl kodlashining cp1251/UTF-8 to‘qnashuvi.
- **Coverage 23 %** — GUI amalda testlanmagan.
- **Litsenziya holati, yangilanish holati, obuna muddati** UI’da umuman ko‘rinmaydi.
- Profil tanlansa ham, uning 4 ta sozlamasi pipeline’da qo‘llanmaydi (6-modulga qarang).

**Yetishmayotgan:** timeline prevyu, ko‘p klipli render tugmasi, eksport presetlari, bekor qilish/uzilish boshqaruvi (testlanmagan), xato holatlari uchun doimiy log paneli, klaviatura bilan to‘liq navigatsiya (a11y tekshirilmagan).

**Test:** 23 % coverage; headless GUI testi yo‘q; `pytest-qt` bog‘liqligi bor, lekin ishlatilmaydi.

**Mustaqil ishlash (OpenCode):** **A** — mojibake tuzatish, faylni 3–4 kichik modulga bo‘lish, tkinter uchun headless testlar, matnlarni UTF-8 ga majburlash. **C** — UX qayta dizayni va PySide6’ga ko‘chish.

**Bog‘liqlik:** `automation`, `creative_profiles`, `premiere_bridge`, `analysis`.

---

## 5. Modul 3 — Premiere CEP ko‘prigi

**Fayllar:** `premiere-extension/main.js` (98), `host.jsx` (25), `index.html` (33), `CSXS/manifest.xml` (24), `CSInterface.js` (**457 bayt** — Adobe’ning rasmiy kutubxonasi emas, qo‘lda yozilgan stub), `README.md`; Python tomoni `src/wedding_editor/premiere_bridge.py`.

**Hozirgi imkoniyatlar (PASS — faqat Python tomoni):**

- Faqat `127.0.0.1` loopback, token autentifikatsiyasi, `Origin` cheklovi, chegaralangan navbat (bounded queue).
- XML fayl `output_root` ichida bo‘lishi shart — papkadan tashqariga chiqish rad etiladi.
- Bitta buyruq: `import_xml`. `host.jsx` faqat `app.project.importFiles(...)` chaqiradi va natijani matn bilan qaytaradi.
- Coverage 75 %.

**Buzilgan / tugallanmagan:**

- **Panel hech qachon Premiere’da o‘rnatilmagan va sinalmagan** — buni `premiere-extension/README.md` o‘zi tan oladi. Audit davomida tekshirilmadi (Premiere’ga tegish taqiqlangan).
- `CSInterface.js` — 457 baytli stub; rasmiy Adobe CEP kutubxonasi emas. Real CEP API’lari (evalScript, event, theme) to‘liq bo‘lmasligi mumkin.
- `.zxp` imzolash/o‘rnatish skripti, debug rejimi, panel ichida xato ko‘rsatish yo‘q.
- JS tomonida **0 ta test**.

**Yetishmayotgan:** o‘rnatish yo‘riqnomasi va skripti, media relink, sequence yaratish, ko‘p trekli joylashtirish, render queue, import natijasini tekshirish (timeline verification), panelda holat polling.

**Mustaqil ishlash (OpenCode):** **A** — Python tomoni testlari, o‘rnatish hujjati, panelda xato/holat ko‘rsatish. **B** — to‘liq ko‘prik arxitekturasi (relink, render, verification). **C** — real Premiere’da sinash (faqat foydalanuvchi ishtirokida, ruxsat bilan).

**Bog‘liqlik:** `xml_exporter`, `automation`, GUI.

---

## 6. Modul 4 — XML / EDL timeline

**Fayllar:** `analysis/edl_builder.py`, `analysis/xml_exporter.py`, `analysis/shots_io.py`, `analysis/timebase.py`, `automation.py` (`edl.json`, `premiere_import.xml`).

**Hozirgi imkoniyatlar (PASS):**

- FCP7 (`xmeml`) formatida XML generatsiya qilinadi, Premiere import qiladi (nazariy jihatdan — real sinov yo‘q).
- `edl.json` — kesim qarorlari (decision list) hujjati sifatida yoziladi.
- Vaqt bazasi (`timebase.py`) va kadr hisoblari ajratilgan.

**Buzilgan / tugallanmagan (DEFECT):**

- **Import qilingan ketma-ketlik amalda jim**: video kliplarda **audio yo‘q**, audio trek faqat ixtiyoriy musiqa uchun yaratiladi. Ya’ni to‘y videosining nutqi/ovozi timeline’da yo‘q.
- **Bitta video trek**, faqat cut (kesim) — B-roll, voiceover, overlay treklari yo‘q.
- **O‘tishlar (transition) eksport qilinmaydi**, holbuki profillarda `dissolve`, `whip_pan`, `zoom_blur` belgilangan.
- **Rang (`color_look`) eksport qilinmaydi.**
- CMX3600 `.edl` fayl eksporti **tasdiqlanmadi** (kodda faqat `edl.json` + XML topildi).
- Marker/chapter, musiqa beat’ga snap qilish yo‘q.

**Yetishmayotgan:** ko‘p trekli timeline modeli, klip audiosi, transition/color effektlari, musiqa aralashmasi (ducking), eksport sxemasi versiyalash.

**Test:** exporter uchun unit testlar bor; Premiere tomonidagi **semantik** natija (sequence to‘g‘ri keldimi) testlanmagan — bu faqat C da mumkin.

**Mustaqil ishlash (OpenCode):** **A** — XML sxema validatsiyasi, unit testlar, audio trek qo‘shish (texnik jihat). **B** — ko‘p trekli timeline modeli va transition/color arxitekturasi. **C** — Premiere’da qabul qilinishini tasdiqlash.

**Bog‘liqlik:** `edit_decisions`, `creative_profiles`, `automation`, CEP ko‘prigi.

---

## 7. Modul 5 — AI media tahlili

**Fayllar:** `analysis/runner.py`, `scene_detector.py`, `sync_runner.py`, `audio_sync.py`, `quality.py`, `media_model.py`, `scene_params.py`.

**Hozirgi imkoniyatlar (PASS — evristika darajasida):**

- Sahna aniqlash: **PySceneDetect**.
- Sifat baholash: **OpenCV** Laplacian (o‘tkirlik) + ekspozitsiya + kontrast; metod nomi `opencv_laplacian_exposure_contrast`. Saqlash nisbati **qat’iy 70 %**.
- Kameralar sinxronizatsiyasi: har bir kamera papkasidan ffmpeg bilan WAV ajratish, keyin birinchi kameraga nisbatan **audio konvert (envelope) o‘zaro korrelyatsiyasi**.
- `automatic_timeline_alignment: False` — avtomatik vaqt tekislash **ataylab o‘chirilgan**.

**Buzilgan / tugallanmagan:**

- **“AI” atamasi ortida ML model yo‘q** — faqat CV/signal evristikasi.
- **Coverage juda past**: runner 18 %, sync_runner 15 %, quality 36 %.
- `face_ratio` va `weights` (`weights.yaml`) **ishlatilmaydi** — yuz aniqlash umuman yo‘q.
- **Beat detection yo‘q** — `cut_on: downbeat/beat` bajarilmaydi.
- Nutq/semantika, barqarorlik (stability), dublikat/take ajratish yo‘q.
- 70 % qat’iy chegara profilga moslashmaydi.

**Yetishmayotgan:** beat/ritm aniqlash, yuz va emotsiya, stabilizatsiya sifati, semantik saralash, take/dublikat guruhlash, ishonch (confidence) modeli, aniqlik eval to‘plami.

**Mustaqil ishlash (OpenCode):** **A** — determinizm, timeout, log, xato boshqaruvi, testlar (18 % → 80 %). **B** — algoritmlar (beat, yuz, stability, semantik). **C** — inson bilan solishtirilgan aniqlik eval’i.

**Bog‘liqlik:** `edl_builder`, `creative_profiles`, `automation`.

---

## 8. Modul 6 — Yettita kreativ profil

**Fayllar:** `configs/creative_profiles.yaml` (129 satr), `core/creative_profiles.py`, `analysis/edit_decisions.py`, `gui.py`, `automation.py`.

**Tasdiqlangan 7 profil:** `wedding_cinematic`, `event_documentary`, `commercial_brand`, `product_showcase`, `social_reels`, `automotive_dynamic`, `custom_flexible`. Har birida: `shot_min/max_seconds`, `cut_on`, `transition`, `transition_frames`, `music_sync`, `color_look`, `analysis_modules`, o‘lcham/fps.

**Hozirgi imkoniyatlar (PASS):**

- YAML yuklanadi, pydantic bilan validatsiya qilinadi, GUI’da tanlanadi, loyiha turiga moslik tekshiriladi.
- `automation` hisobotida halol tarzda `profile_settings_pending: ["shot_pacing", "transition_effects", "color_look", "beat_sync"]` yoziladi.

**Buzilgan / tugallanmagan:**

- **Amalda faqat 2 narsa qo‘llanadi**: sequence formati/nomi va kamera-sync’ni o‘tkazib yuborish. Qolgan **4 ta asosiy kreativ sozlama bajarilmaydi**.
- `build_edit_decisions()` (shot_min/max, transition, color_look, cut_on, music_sync) **faqat testlarda** chaqiriladi — real pipeline’ga ulanmagan.
- Profilga mos sifat chegaralari yo‘q (70 % hamma uchun bir xil).

**Yetishmayotgan:** 4 ta sozlamani pipeline’ga ulash, profil bo‘yicha sifat vaznlari, profil bo‘yicha musiqa/ritm siyosati.

**Test:** `edit_decisions` testlari bor, lekin ular **ishlatilmayotgan kodni** tekshiradi — bu “yashil, ammo foydasiz” holat.

**Mustaqil ishlash (OpenCode):** **A** — shot_pacing’ni deterministik ulash va testlash mumkin. **B** — “qaysi profil qanday his qilishi kerak” kreativ xaritalash. **C** — natijani vizual baholash.

**Bog‘liqlik:** `edl_builder`, `xml_exporter`, `quality`, `automation`.

---

## 9. Modul 7 — Render va eksport

**Fayllar:** `gui.py` (`render_single_clip_preview`), `automation.py` (hisobotlar), `core/pinned_tools.py`, `tools/ffmpeg/VERSION.lock`.

**Hozirgi imkoniyatlar (PASS):**

- Bitta klipdan **≤60 soniya** preview render.
- ffmpeg **9.0.2-essentials** versiyasi qotirilgan, fayl hajmi va SHA-256 `VERSION.lock` da, ishlatishdan oldin **eksklyuziv handle** bilan tekshiriladi.
- ffmpeg ishlashidan oldin/keyin manba fayl SHA-256 va `mtime` tekshiriladi (o‘zgarmaganiga ishonch).

**Buzilgan / tugallanmagan:**

- **Timeline render yo‘q** — `edl.json` dan butun film yig‘ilmaydi, concat/trim/mix yo‘q.
- Eksport presetlari (H.264 bitrate, audio 48 kHz, color space) yo‘q.
- Audio mikslash (musiqa + asl ovoz) yo‘q.
- Progress/bekor qilish, xatodan tiklanish testlanmagan.

**Yetishmayotgan:** timeline render pipeline, presetlar, apparat tezlashtirish, render navbati, sifat nazorati (QC) eksportdan keyin.

**Test:** preview yo‘li qisman qoplangan; timeline render uchun test yo‘q (chunki modul yo‘q).

**Mustaqil ishlash (OpenCode):** **A** — ko‘p klipli render’ni muhandislik sifatida qurish mumkin. **B** — sifat/format maqsadlari va preset siyosati. **C** — mijoz didi bo‘yicha qabul.

**Bog‘liqlik:** `edl_builder`, `pinned_tools`, `safe_io`, GUI.

---

## 10. Modul 8 — Litsenziya va obuna

**Fayllar:** `src/wedding_editor/licensing/{models,verifier}.py`, `backend/licensing/{authority,subscription_registry,trial_registry}.py`, `docs/licensing-contract.md`.

**Hozirgi imkoniyatlar (PASS — kutubxona darajasida):**

- **Ed25519 imzo** tekshiruvi, `key_id` bilan kalit tanlash, base64url dekodlash, qat’iy uzunlik nazorati.
- `device_id` bog‘lanishi, `not_activated` holati, **oflayn grace** (`OFFLINE_PAID_GRACE_SECONDS`), rejim (plan) modeli.
- `subscription_registry.py` — 395 satrlik SQLite registri: aktivatsiya kalitlari, qurilma o‘rindiqlari (seats), kalit rotatsiyasi, bekor qilish (revocation), ro‘yxat.
- `trial_registry.py` — sinov muddati registri.

**Buzilgan / tugallanmagan (CRITICAL):**

- **Ilovaga ulanmagan.** `LicenseVerifier` / `LicenseDecision` faqat o‘z paketi va testlarida uchraydi — `cli.py`, `gui.py`, `automation.py` da **birorta chaqiruv yo‘q**.
- **`device_id` hech qayerdan olinmaydi** (mashina barmoq izi moduli yo‘q).
- **Token saqlash yo‘q** (DPAPI yo‘q) — foydalanuvchi litsenziyasi saqlanmaydi.
- **Backend bilan aloqa yo‘q** — HTTP klient yo‘q, heartbeat/revocation tekshiruvi yo‘q, server sinxronizatsiyasi yo‘q.
- Muddat tugashi, qurilma limiti, “qulf” UI’si yo‘q.

**Test:** verifier 79 %; registrlar testlangan (`pytest` 432 ichida), lekin **backend coverage o‘lchanmagan**.

**Mustaqil ishlash (OpenCode):** **A** — ulash mexanikasi (device_id, DPAPI, gating nuqtalari). **B** — biznes qoidalar (narx, grace, seats, revocation siyosati). **C** — to‘liq tijoriy oqim.

**Bog‘liqlik:** GUI, CLI, backend, updater.

---

## 11. Modul 9 — Admin panel (backend + UI)

**Fayllar:** `backend/licensing/*`, `backend/updates/authority.py`. Boshqa hech narsa.

**Hozirgi imkoniyatlar (PASS):**

- SQLite sathidagi funksiyalar: kalit yaratish, aktivatsiya, bekor qilish, ro‘yxatlash.

**Buzilgan / tugallanmagan (CRITICAL):**

- **Admin panel yo‘q — 0 %.** `pyproject.toml` da **hech qanday web freymvork yo‘q** (fastapi/flask/django/aiohttp/starlette — 0 moslik). HTTP API yo‘q. HTML/JS faqat CEP panelida.
- **Autentifikatsiya/avtorizatsiya yo‘q** — registr funksiyalari to‘g‘ridan-to‘g‘ri chaqirilsa, har kim kalit bera oladi.
- Admin harakatlari auditi, rol (RBAC), sahifalash/filtr, eksport, dashboard — yo‘q.
- Hozir obunani boshqarishning yagona yo‘li — **SQLite’ga qo‘lda kirish**.

**Yetishmayotgan:** API qatlami, auth (admin login + 2FA), RBAC, audit trail, UI (ro‘yxat/qidirish/bekor qilish), hisobotlar, backup siyosati.

**Test:** 0 % (test yo‘q).

**Mustaqil ishlash (OpenCode):** **B** — avval arxitektura (hosting, auth modeli, rollar, audit). Keyin **A** (kod) va **C** (deploy/ekspluatatsiya). Yakka holda “qaysi huquq kimga” qarorini agent qabul qilmasligi kerak.

**Bog‘liqlik:** litsenziya registri, updater authority.

---

## 12. Modul 10 — Updater va xavfsizlik

**Fayllar:** `src/wedding_editor/updater/{models,verifier,manager}.py`, `backend/updates/authority.py`, `docs/updater-contract.md`, `core/{runtime_guard,audit,safe_io,pinned_tools,policy}.py`.

**Hozirgi imkoniyatlar (PASS):**

- Update manifest: **Ed25519 imzo**, `key_id`, imzo uzunligi nazorati; har bir komponent uchun **SHA-256 + hajm**.
- `UpdateManager` paketni yuklab, **imzo va hashni tekshiradi, staging papkasiga qo‘yadi**; staging nomi `id-version-sha12.package`.
- ffmpeg/ffprobe pin: versiya + hajm + SHA-256 + eksklyuziv fayl handle.
- `runtime_guard`: ffmpeg’da `pipe:`, `concat:`, `http:`, `crypto:` kabi protokol sxemalarini bloklaydi (argument injection himoyasi).
- `SafeWriter`: bitta yozish yo‘li, **no-clobber** (mavjud fayl ustiga yozmaslik).
- `AuditLog`: **hash zanjiri** bilan o‘zgarmaslik tekshiruvi (`protect-audit-verify`).
- `ProtectionPolicy`: manba (read-only) / chiqish / staging rollari ajratilgan.

**Buzilgan / tugallanmagan:**

- **O‘rnatish va rollback yo‘q** — dizayn bo‘yicha (`verify + stage`). Ya’ni yangilanish foydalanuvchiga yetib bormaydi.
- **DPAPI yo‘q**, **Authenticode/kod imzosi yo‘q**, TLS siyosati hujjatlashtirilmagan.
- Updater kalitlari uchun rotatsiya/revocation jarayoni tavsiflanmagan.
- Yangilanish UI’si (mavjud versiya, progress, xato) yo‘q.

**Maxfiylik topilmasi (HIGH):** `configs/local.yaml` da real mijoz papkasi `F:\Transfer_Abdulloh` va `E:\Wedding_Editor_Output` yozilgan. Bu fayl boshqasiga yuborilsa yoki repo’ga tushsa — mijoz ma’lumoti oshkor bo‘ladi. Papka audit davomida ochilmadi.

**Test:** verifier 71 %, manager staging testlari bor; o‘rnatish yo‘li yo‘qligi sababli test ham yo‘q.

**Mustaqil ishlash (OpenCode):** **A** — DPAPI token saqlash, `local.yaml` ni namuna faylga ajratish, `.gitignore`-uslub himoya. **B** — install/rollback arxitekturasi, imzolash zanjiri. **C** — reliz jarayoni va kalit boshqaruvi.

**Bog‘liqlik:** litsenziya, backend, `pinned_tools`, audit.

---

## 13. Modul 11 — Testlar

**Fayllar:** `tests/` — 28 fayl, 5 112 satr; `.hypothesis/` (property-based testlar ishlatilganini ko‘rsatadi).

**Hozirgi holat (PASS/FAIL):**

- `pytest -q` → **432 passed** (13.63 s) — tez va barqaror. PASS.
- Coverage **70.41 %** < 85 % → **FAIL**.
- `ruff` 2 xato, `mypy` 2 xato → **FAIL**.
- `backend/` coverage **o‘lchanmagan**.
- GUI 23 %, `analysis/runner` 18 %, `sync_runner` 15 % — eng zaif joylar.
- **Premiere integratsiyasi uchun 0 test**, JS uchun 0 test, GUI E2E 0 test.
- `docs/00_baseline.md` raqamlari haqiqatga mos emas.

**Mustaqil ishlash (OpenCode):** **A** — to‘liq. Coverage ko‘tarish, lint/type tuzatish, baseline’ni yangilash, backend’ni coverage’ga qo‘shish, artefaktlarni tozalash.

**Bog‘liqlik:** barcha modullar (test — kesishuvchi qatlam).

---

## 14. Ish taqsimoti: A / B / C

### A — OpenCode yakka o‘zi mustaqil bajaradi (foydalanuvchi media’si, Premiere va mijoz ma’lumotisiz)

| # | Vazifa | Modul |
|---|--------|-------|
| A1 | `ruff` 2 + `mypy` 2 xatosini tuzatish | 11 |
| A2 | Coverage 70 % → 85 % (avval `gui`, `runner`, `sync_runner`, `quality`) | 11, 2, 5 |
| A3 | `backend/` ni coverage hisobiga qo‘shish | 11, 8, 9 |
| A4 | `docs/00_baseline.md` ni haqiqiy raqamlar bilan yangilash | 1 |
| A5 | GUI mojibake’ni tuzatish (9 joy) + UTF-8 majburlash | 2 |
| A6 | `gui.py` ni 3–4 modulga bo‘lish + headless testlar | 2 |
| A7 | O‘lik `styles.yaml` / `weights.yaml` ni olib tashlash yoki ulash | 1, 6 |
| A8 | PySide6/tkinter nomuvofiqligini hal qilish (deps + `doctor`) | 1, 2 |
| A9 | `local.yaml` ni `local.example.yaml` ga ajratish, sirni himoyalash | 10 |
| A10 | `.hypothesis/`, `.pytest-tmp/` artefaktlarini tozalash | 1 |
| A11 | XML eksportga klip audiosini qo‘shish + sxema testlari | 4 |
| A12 | Bitta klip preview render’ini mustahkamlash + testlar | 7 |
| A13 | `device_id` + DPAPI token saqlash mexanizmi (qoidalarsiz) | 8, 10 |
| A14 | CEP uchun o‘rnatish yo‘riqnomasi + panel xato ko‘rsatishi | 3 |

### B — ChatGPT arxitektura/algoritm dizayni qilishi shart (qarorlar va modellashtirish)

| # | Vazifa | Sabab |
|---|--------|-------|
| B1 | Ko‘p trekli timeline modeli (video/B-roll/voiceover/audio + transition/color) | mahsulot semantikasi |
| B2 | Litsenziya biznes qoidalari: planlar, seats, grace, revocation, offline siyosati | tijoriy qaror |
| B3 | Admin panel arxitekturasi: hosting, auth, RBAC, audit, API shakli | xavfsizlik va huquq |
| B4 | Updater install/rollback + imzolash zanjiri | xavfsizlik arxitekturasi |
| B5 | AI algoritmlari: beat/ritm, yuz, stability, take ajratish, confidence | signal/ML dizayni |
| B6 | Profil → kreativ xaritalash (nima uchun qaysi parametr) | did va mahsulot |
| B7 | Sifat chegaralarini profillash (qat’iy 70 % o‘rniga) | algoritm siyosati |
| B8 | Eval strategiyasi: nima “yaxshi montaj” hisoblanadi, o‘lchov | metodologiya |
| B9 | Render preset va sifat maqsadlari | mahsulot talabi |

### C — birgalikda (agent tayyorlaydi, foydalanuvchi qaror/sinov qiladi)

| # | Vazifa | Nega birgalikda |
|---|--------|-----------------|
| C1 | Premiere CEP’ni real Premiere’da sinash | foydalanuvchi muhiti, ruxsat kerak |
| C2 | Import qilingan sequence’ni vizual tekshirish (audio/transition) | inson ko‘zi |
| C3 | GUI qayta dizayni va PySide6’ga ko‘chish qarori | did + texnik |
| C4 | Litsenziya gating’ini UI’ga ulash va sinovdan o‘tkazish | biznes + kod |
| C5 | Admin panelni joylashtirish (deploy) | infratuzilma |
| C6 | Updater reliz oqimini sinash | kalitlar/imzolar |
| C7 | AI natijalarini inson montaji bilan solishtirish | sub’ektiv sifat |

---

## 15. Topilgan muammolar (ustuvorlik bilan)

**P0 — mahsulotni to‘sadi:**

1. **Coverage darvozasi yiqilgan**: 70.41 % < 85 %. Har qanday reliz shu bilan bloklanadi.
2. **Litsenziya va obuna ilovaga ulanmagan** — sotish himoyasi qog‘ozda.
3. **Admin panel yo‘q** — obunani boshqarish imkonsiz (faqat qo‘lda SQLite).
4. **Import qilingan timeline jim va “yalang‘och”** — klip audiosi, transition, color yo‘q. Mijozga beriladigan natija emas.
5. **Timeline render yo‘q** — faqat ≤60 s bitta klip preview.

**P1 — jiddiy:**

6. **CEP paneli hech qachon Premiere’da sinalmagan**; `CSInterface.js` — 457 baytli stub.
7. **GUI mojibake** (9 joy) va **23 % coverage**.
8. **PySide6 ↔ tkinter nomuvofiqligi**; `doctor` majburiy `PySide6` tekshiradi.
9. **Profillarning 4 ta asosiy sozlamasi bajarilmaydi**; `build_edit_decisions` faqat testlarda.
10. **`styles.yaml` / `weights.yaml` o‘lik**; `face_ratio` ishlatilmaydi.
11. **`docs/00_baseline.md` eskirgan** — 221 test/87.17 % deb yozilgan, haqiqat 432/70.41 %.
12. **Maxfiylik**: `configs/local.yaml` da real mijoz yo‘li.
13. **`ruff` 2 + `mypy` 2 xatosi**.

**P2 — gigiena va mustahkamlash:**

14. `backend/` coverage o‘lchanmagan.
15. `.hypothesis/` (121 fayl) va `.pytest-tmp/` (188 fayl) loyiha daraxtida.
16. Loyiha **git repo emas** — tarix, diff, rollback yo‘q (audit uchun dalil cheklangan).
17. JS uchun test yo‘q, GUI E2E yo‘q.
18. Updater’da o‘rnatish/rollback, DPAPI, kod imzosi yo‘q.

---

## 16. Tavsiya etilgan ish tartibi

1. **Darvoza gigienasi (A1–A5, A10, A13)** — lint/type 0, coverage 85 %, baseline to‘g‘ri, mojibake yo‘q. Bu 1 sprint va u **hammasini ochadi**.
2. **Maxfiylik va konfiguratsiya (A7, A9)** — `local.yaml` tozalash, o‘lik konfiguratsiyalar.
3. **GUI barqarorligi (A6, A8)** — modullashtirish, testlar, framework qarori (C3).
4. **Timeline sodiqligi (B1 → A11 → C1/C2)** — audio, transition, color, ko‘p trek. Bu mahsulot qiymatining yadrosi.
5. **Profil dvigateli (B6/B7 → A)** — 4 ta sozlamani ulash.
6. **Render (B9 → A)** — timeline render + presetlar.
7. **Litsenziya + admin (B2/B3 → A13 → C4/C5)**.
8. **Updater (B4 → C6)** — install/rollback, imzolash.
9. **AI kuchaytirish (B5, B8 → C7)** — beat, yuz, stability, eval.
10. **Premiere real sinovi (C1/C2)** — oxirida emas, 4-bosqichdan keyin darhol.

---

## 17. Birinchi mustaqil vazifa (A)

**“Yashil darvoza” — 1-to‘plam, media’siz va Premiere’siz:**

1. `ruff` (2) va `mypy` (2) xatosini tuzatish; `pytest` yashil qolishi shart.
2. Coverage’ni 85 % ga ko‘tarish, ustuvorlik: `gui.py` (23 %), `analysis/runner.py` (18 %), `analysis/sync_runner.py` (15 %), `analysis/quality.py` (36 %).
3. `backend/` ni coverage o‘lchoviga qo‘shish.
4. `docs/00_baseline.md` ni haqiqiy raqamlar bilan qayta yozish (432 test, aniq coverage, lint/type holati, sana).
5. `.hypothesis/`, `.pytest-tmp/` artefaktlarini tozalash.
6. Natija: `pytest`, `ruff`, `mypy`, `coverage` — **to‘rtala darvoza yashil**, dalil terminalda ko‘rsatiladi.

Bu vazifa hech bir media faylga, `F:\Transfer_Abdulloh` ga, Premiere’ga yoki internetga tegmaydi. Faqat kod va testlar.


## 18. 2026-11-14 — A7: eski konfiguratsiyalarni arxivlash

- configs/styles.yaml va configs/weights.yaml dastur tomonidan yuklanmasligi kod va testlar bo'yicha tekshirildi.
- Ikkala fayl configs/legacy/ ichiga ko'chirildi; baytlar SHA-256 bilan manba, backup va arxiv nusxasi bo'yicha solishtirildi.
- Backup nusxalari ackups/A7-20261114-prearchive/ ichida saqlandi.
- creative_profiles.yaml faol konfiguratsiya sifatida o'z joyida qoldi.
- ace_ratio amaldagi sifat skorerida hisoblanmaydi; eski weights.yaml unga ulanmagan.
- Dastur kodi o'zgartirilmadi. Asl media va mijoz konfiguratsiyasi ochilmadi yoki o'zgartirilmadi.


## 19. 2026-11-14 — B8 evaluation va C7 protokol

### B8 — yakunlandi
- `src/wedding_editor/analysis/evaluation.py` metadata-only evaluator qo‘shildi.
- Shot ID tanlovida precision, recall, F1 va Jaccard hisoblanadi.
- Timeline’da MAIN_VIDEO gap, clip overlap/transition mosligi, profile pacing, track-role coverage va linked audio alignment tekshiriladi.
- Berilgan oldin/keyin hash mapping’lari source integrity bo‘yicha solishtiriladi; evaluator fayllarni o‘zi ochmaydi yoki hash hisoblamaydi.
- `tests/unit/test_evaluation.py`: 8 passed.
- Full suite: 688 passed; `tests/unit/test_gui_window.py` Tcl/Tk muhiti mavjud bo‘lmagani uchun exclude qilingan.
- Ruff `src tests backend`: PASS. Mypy `src backend`: 57 source files, no issues.
- Batafsil metodologiya va cheklovlar `docs/multitrack-timeline-architecture.md`, 23-bo‘limda.

### C7 — protokol va boshlang‘ich validator tayyor
- `docs/human-edit-comparison-protocol.md` dataset manifest, teng sharoitdagi A/B taqqoslash, blind review, 1–5 rubrika va dastlabki release gate’larni belgilaydi.
- `src/wedding_editor/analysis/benchmark.py` da BenchmarkCaseManifest va BlindReviewResult Pydantic contract’lari qo‘shildi.
- Manifest consent, timezone, retention, asset/hash mosligi va SHA-256 formatini tekshiradi; blind review A/B variantlarini AI/human identifikatorisiz saqlaydi.
- `summarize_blind_reviews()` A/B/tie preference, rubric medianlari va reviewerlararo pairwise agreement’ni jamlaydi.
- `tests/unit/test_benchmark.py`: 11 passed.
- Full suite: 699 passed; Tcl/Tk muhiti talab qiladigan GUI window testi exclude qilingan.
- Ruff `src tests backend`: PASS. Mypy `src backend`: 58 source files, no issues.
- Real media, reference edit yoki Premiere project ochilmadi; benchmark/render bajarilmadi.

### Keyingi C7 texnik vazifa
Reviewer kelishuvi/statistik hisobot generatori, ordered-shot/cut timing metrikalari va synthetic case’lar uchun lokal review workflow. Real benchmark faqat aniq ruxsatdan keyin.


## 20. 2026-11-14 — B9 render presetlari va sifat maqsadlari

### B9 — preset siyosati va metadata QC tayyor
- Pinned FFmpeg 9.0.2-essentials_build encoderlari verified handle orqali tekshirildi: libx264, libx265, prores_ks, aac, pcm_s24le.
- src/wedding_editor/render/presets.py da H.264 delivery, H.264 high-quality, HEVC compact va ProRes 422 HQ master presetlari yaratildi.
- Profile width/height/FPS render target’ga olinadi; fit_pad va fill_crop framing siyosatlari ajratildi.
- Render QC codec, container, resolution, rational FPS, frame count, duration, pixel format, Rec.709 tags va audio codec/rate/channel’larni tekshiradi.
- Joriy chroma subsampling presetlari uchun output width/height juft bo‘lishi validatsiya qilinadi.
- tests/unit/test_render_presets.py: 13 passed.
- Full suite: 738 passed; Tcl/Tk GUI window testi exclude qilingan.
- Ruff src tests backend: PASS. Mypy src backend: 61 source files, no issues.

### Chegaralar
- B9 render preset va acceptance/QC kontraktini belgilaydi, timeline render engine’ni emas.
- Timeline concat/mix, loudness, subtitle burn-in, hardware acceleration, queue/progress/cancel/resume va perceptual QC hali yo‘q.
- B9 yakunlangan paytda single-clip preview hali yangi preset katalogiga ulanmagan edi; integratsiya keyingi A12 bosqichida bajarildi (21-bo‘lim).
- Haqiqiy media yoki Premiere project ochilmadi; render bajarilmadi.

### Keyingi bosqich
B9 dan keyingi texnik ish — V3 timeline renderer arxitekturasi va A12 preview preset integratsiyasi. Real render sinovi uchun alohida ruxsat talab qilinadi.


## 21. 2026-11-14 — A12 preview preset integratsiyasi

### A12 — yakunlandi (synthetic testlar bilan)
- gui_media single-clip preview endi B9 h264_preview presetini ishlatadi: libx264 CRF 23, veryfast, AAC 128 kbps, 48 kHz stereo, yuv420p va Rec.709.
- Preview output FPS AppConfig export sequence FPS qiymatidan olinadi; width/height source probe metadata’dan olinadi va juft o‘lcham talabi tekshiriladi.
- fit_pad aspect siyosati preview’da source aspect’ni saqlaydi.
- FFprobe natijasi strict RenderProbe modeliga parse qilinadi; codec, resolution, FPS, frame count, duration, pixel format, Rec.709 va audio parametrlari QC qilinadi.
- SourceReader oldin/keyin digest tekshiruvi saqlangan; output no-clobber SafeWriter orqali yaratiladi.
- tests/unit/test_render_presets.py: 16 passed; tests/unit/test_gui_preview_coverage_paths.py: 6 passed.
- Full suite: 742 passed; Tcl/Tk GUI window testi exclude qilingan.
- Ruff src tests backend: PASS. Mypy src backend: 61 source files, no issues.

### Chegaralar
- Faqat synthetic FFprobe/tool runner natijalari bilan sinovdan o‘tkazildi. Haqiqiy klip preview render qilinmadi.
- UI preset selector yo‘q; preview h264_preview presetini default ishlatadi.
- Timeline render engine, audio mix/loudness, subtitles, queue/progress/cancel va perceptual QC hali yo‘q.
- Asl media va Premiere project ochilmadi yoki o‘zgartirilmadi.

### Keyingi bosqich
V3 multi-track timeline renderer arxitekturasi va render queue/QC orchestration. Haqiqiy media renderi uchun alohida aniq ruxsat talab qilinadi.


## 22. 2026-11-14 — V3 timeline renderer arxitekturasi

- docs/timeline-renderer-architecture.md yaratildi.
- Pipeline preflight → trusted media resolve → pure RenderPlan → pinned FFmpeg execution → FFprobe/B9 QC → source digest verification → success receipt tarzida ajratildi.
- V1 scope: MAIN_VIDEO hard cuts, keyingi testli bosqichda dissolve, BROLL/OVERLAY, audio trim/gain/pan/fade/mix.
- TimelineV3 dagi TITLE text payload’i yo‘qligi, LUT resolver yo‘qligi va advanced transition graph’lari hali yo‘qligi sababli bu funksiyalar preflight’da fail-closed bo‘lishi belgilandi.
- Frame/sample conversion Fraction bilan, source path resolver trusted media index orqali ishlashi, subprocess shell=False va no-clobber output siyosati belgilandi.
- Bu arxitektura hujjati; renderer kodi yoki real media renderi bajarilmadi.

Keyingi kod vazifasi: immutable RenderPlan/RenderInput/RenderJob modellari va trusted media resolver. Keyingi real render/Premiere testlari alohida ruxsat talab qiladi.

## 23. 2026-11-14 — RenderPlan preflight va MAIN_VIDEO filter-graph kompilyatori

### Amalga oshirilgan ishlar
- src/wedding_editor/render/plan.py da immutable ResolvedMediaAsset, ResolvedAudioStream, RenderInput, RenderPlan, RenderJob va RenderPreflightReport modellarini yaratildi.
- Trusted media index orqali media ID mosligi, absolute/clean source path, SHA-256 formati, source duration va FPS mosligi tekshiriladi. Bu bosqich media fayllarni ochmaydi va hashni qayta hisoblamaydi.
- Preflight faqat bitta enabled MAIN_VIDEO track va uzluksiz, overlap/gap bo‘lmagan hard-cut ketma-ketlikni qabul qiladi. Boshqa enabled tracklar va transitionlar blocker bilan rad etiladi.
- src/wedding_editor/render/filtergraph.py da native source frame trim, timestamp reset, profile scale/pad/crop/FPS normalization va hard-cut concat uchun sof filter-graph compiler yaratildi.
- Compiler faqat v:<index> stream selector formatini qabul qiladi; preset mismatch, clip duration mismatch, gap/overlap va total frame mismatch holatlarini rad etadi.
- docs/render-plan-contract.md va docs/render-filtergraph-contract.md kontraktlari yaratildi; docs/timeline-renderer-architecture.md 11-bo‘lim bilan yangilandi.
- Yangi testlar: test_render_plan.py va test_render_filtergraph.py; jami 18 targeted test PASS.
- Ruff: PASS. Mypy: 63 source files, no issues.
- To‘liq test suite: 760 passed (tests/unit/test_gui_window.py Tcl/Tk muhitiga bog‘liqligi sababli exclude).

### Muhim chegaralar
- Bu hali ijro etiladigan renderer emas. FFmpeg subprocess executor, output commit, progress/cancel, source digest runtime verification va post-render QC orchestration yo‘q.
- Audio, B-roll, overlay, title, transition, color look va subtitle render qilinmaydi; preflight ularni hozircha fail-closed rad etadi.
- Faqat synthetic test metadata va yo‘llar ishlatildi. Asl media ochilmadi, FFmpeg render bajarilmadi, Premiere ishga tushirilmadi.
- plan.py dagi preflight tuzatishidan oldingi nusxa SHA-256 tekshirilgan holda backups\render-plan-preflight-fix-20261114\ ichida saqlandi.
- Hujjatlar uchun oldingi nusxalar SHA-256 bilan tekshirilib backups\render-filtergraph-docs-20261114\ ichida saqlandi.

### Keyingi vazifa
Executor arxitekturasi: pinned FFmpeg handle, shell=False, aniq input mapping, unique no-clobber output, pre/post source digest tekshiruvi, FFprobe QC va faqat muvaffaqiyatli tekshiruvdan keyingi render receipt. Real media ishlatishdan oldin synthetic lavfi testlar bilan cheklanish.


## 24. 2026-11-14 - V1 Render Executor xavfsiz ijro qatlami

### Amalga oshirilgan ishlar
- `src/wedding_editor/render/executor.py` yaratildi: immutable RenderJob uchun V1 MAIN_VIDEO hard-cut render orchestration.
- Executor RenderPlan profile ID va rational FPS mosligini tekshiradi; job ID qat'iy formatda, output esa ProtectionPolicy.output_root ichida bo'lishi shart.
- Mavjud output va receipt rad etiladi. FFmpeg argumentlari aniq `-i` mapping, filter_complex, `-map [vout]`, aniq frame count, `-n`, `-an` bilan tuziladi.
- Faqat VERSION.lock orqali e'lon qilingan pinned ffmpeg.exe/ffprobe.exe ishlatiladi. run_tool shell=False, pinned verified handle va filesystem policy tekshiruvlarini bajaradi.
- Har bir noyob manba SourceReader orqali renderdan oldin SHA-256 bilan tekshiriladi va RenderPlan hashiga solishtiriladi; FFmpeg'dan keyin hamda QC'dan keyin qayta tekshiriladi.
- FFprobe natijasi container, codec, o'lcham, FPS, pixel format, Rec.709 metadata, duration va frame count bo'yicha tekshiriladi. V1 kutilmagan audio streamni ham rad etadi.
- Output hash/size olinadi va faqat barcha tekshiruvlar o'tgandan keyin SafeWriter orqali `karimov-render-receipt/1` no-clobber receipt yoziladi.
- Xato yoki qisman render bo'lsa success receipt yaratilmaydi. Qisman output avtomatik o'chirilmaydi, ko'chirilmaydi yoki qayta nomlanmaydi.
- `docs/render-executor-contract.md` va `docs/timeline-renderer-architecture.md` yangilandi.

### Tekshiruvlar
- `tests/unit/test_render_executor.py`: 10 test PASS.
- Render plan, filtergraph, presets va executor birgalikda: 44 test PASS.
- Ruff src/tests/backend: PASS. Mypy: 64 source files, no issues. Full suite: 770 passed (tests/unit/test_gui_window.py excluded because the Tcl/Tk window test requires a GUI session).
- Faqat sintetik fayllar, fake reader/pinned metadata va injected mock runner ishlatildi. Haqiqiy FFmpeg ishga tushirilmadi, asl media ochilmadi, Premiere ishlatilmadi.

### Chegaralar
- Bu bosqich V1 MAIN_VIDEO hard-cut uchun executor karkasini va testlangan orchestrationni beradi, ammo hali haqiqiy render bilan tasdiqlanmagan.
- Audio, B-roll, overlay, title, transition, color look, subtitle, progress/cancel, queue va GUI integratsiyasi yo'q.
- Keyingi bosqich: synthetic lavfi test media yaratib, faqat vaqtinchalik test katalogida haqiqiy FFmpeg→FFprobe end-to-end sinovini o'tkazish. Bu user media emas, ammo haqiqiy FFmpeg jarayoni bo'lgani uchun ishga tushirishdan oldin alohida tasdiq olinadi.

## 25. 2026-11-14 - AI EDL v2 to RenderJob adapter

- `src/wedding_editor/render/edl_adapter.py` bridges the current AI pipeline EDL v2 into the immutable V3 MAIN_VIDEO hard-cut RenderJob supported by the V1 executor.
- The adapter accepts only video items on track 1, speed 1.0, hard cuts, profile-matched sequence settings and trusted indexed video media with matching identity/FPS/duration. It rejects unsupported items, tracks, transitions, missing media and invalid output destinations.
- Source SHA-256 is copied from the trusted index into RenderPlan; the adapter does not hash or open files. Runtime source integrity checks remain in executor.py.
- `tests/unit/test_render_edl_adapter.py`: 10 tests PASS. Ruff passed; mypy passed for 66 source files. Full suite verification is recorded after the final adapter revision.
- Limitations remain: AI EDL ordering is currently source-document order with quality filtering, not semantic or beat-aware planning. Audio mix, B-roll, overlays, titles, transitions, color, subtitles, GUI render queue and Premiere handoff are not complete. No real FFmpeg render or Premiere operation was performed.


## 26. 2026-11-14 ? AI Auto Pipeline ? RenderJob avtomatik integratsiyasi

- `src/wedding_editor/automation.py` endi profil tanlangan auto pipeline yakunida AI EDL v2 ni RenderJob adapteriga avtomatik uzatadi. `render_preset_id` parametri mavjud; default `h264_delivery`.
- Har bir ishlatiladigan manba `SourceReader.check()` orqali SHA-256 qilinadi; media index?dagi SHA mavjud bo?lsa, joriy digest bilan solishtiriladi. Trusted asset mapping?da faqat tekshirilgan manba digest?i ishlatiladi.
- Tayyor manifest `render_job.json`, preflight natijasi `render_job_report.json` ga yoziladi. `auto_report.json` manifest tayyorligini va audio cheklovini aks ettiradi.
- Render avtomatik bajarilmaydi. `execution=not_started`; V1 executor faqat ovozsiz MAIN_VIDEO hard-cut qo?llaydi. Musiqa va original audio Premiere XML?da qoladi, V1 RenderJob?da render qilinmaydi.
- Profil berilmagan legacy pipeline RenderJob yaratmaydi; hisobotda profile talab qilinishi qayd etiladi.
- `tests/unit/test_automation.py` va `tests/unit/test_render_edl_adapter.py`: 12 targeted test PASS. Faqat synthetic test fayllari ishlatildi.
- Bu integratsiya haqiqiy FFmpeg/FFprobe renderi yoki Premiere tekshiruvi emas. User media ochilmadi, o?zgartirilmadi yoki ko?chirilmadi.


## 27. 2026-11-14 ? Original audio va musiqa miksining V1 render integratsiyasi

- RenderPlan `ResolvedAudioAsset` va `RenderAudioInput` orqali video kliplarga bog?langan original audio hamda bitta tashqi musiqa assetini ifodalaydi.
- EDL adapter har bir tanlangan video klipning audio streamlarini shu video FFmpeg inputiga bog?laydi; native source frame intervali source sample intervaliga Fraction yordamida aylantiriladi. Musiqa alohida input bo?lib, default gain -12 dB.
- Filtergraph original audio/musiqani native sample trim, 48 kHz resample, stereo conversion, gain/pan/fade, sequence delay, exact-length pad/trim, amix va 0.95 peak limiter bilan birlashtiradi.
- Executor video va tashqi audio manbalarining SHA-256 qiymatini render oldidan/keyin tekshiradi, `[aout]` ni map qiladi va FFprobe orqali preset audio codec/rate/channel QC bajaradi. Audio rejalashtirilmagan bo?lsa `-an` va unexpected-audio reject saqlanadi.
- Non-zero audio stream start offset va source audio duration yetishmasligi fail-closed blocker hisoblanadi. Voiceover/SFX, loudness normalization, ducking, beat-aware music edits va UI audio controls keyingi bosqich.
- Yangi `docs/render-audio-mix-contract.md` kontrakti yaratildi.
- Targeted synthetic tests: 45 passed. Ruff `src tests backend`: PASS. Mypy `src backend`: 66 source files, no issues. Full suite: 820 passed; GUI window test excluded due to Tcl/Tk GUI-session requirement.
- Hech qanday FFmpeg/FFprobe render jarayoni yoki Premiere ishga tushirilmadi; user media ochilmadi.


## 28. 2026-11-14 ? GUI?dan xavfsiz RenderJob ijrosi

- `src/wedding_editor/gui_render.py` qo?shildi: manifest faqat OUTPUT ichidan yuklanadi, RenderJob qayta validatsiya qilinadi, SOURCE/OUTPUT rollari tekshiriladi, symlink/mavjud output/mavjud receipt rad etiladi.
- GUI?da `Yakuniy videoni render qilish` tugmasi AI Auto Montaj RenderJob tayyorlagandan keyingina faollashadi. Foydalanuvchi tasdiqlash oynasida rozilik bermasa FFmpeg ishga tushmaydi.
- `gui_workers.py` RenderJob worker?i FFmpeg ijrosini background thread?da bajaradi va progress/complete/failure event?larini queue orqali uzatadi. GUI progress bar va natija holatini yangilaydi.
- Yangi media indeksi tanlanganda eski manifest va Premiere XML havolalari bekor qilinadi. Xatodan qolgan partial output o?chirilmaydi yoki ustidan yozilmaydi.
- Headless `test_gui_modularization.py`: 43 passed; manifest no-clobber, SOURCE/OUTPUT checks, worker progress va failure tekshirildi. Yakuniy Ruff: PASS; Mypy: 67 source files, no issues; full suite: 825 passed (GUI window test excluded).
- Haqiqiy GUI oynasi, FFmpeg render va Premiere import sinovi bu bosqichda bajarilmadi.


## 29. 2026-11-14 ? Birinchi haqiqiy synthetic FFmpeg audio/video render

- Pinned FFmpeg/FFprobe 9.0.2 VERSION.lock + SHA-256 verification PASS.
- Synthetic MP4 + original-audio WAV + music WAV bilan `h264_delivery` RenderJob real FFmpeg orqali bajarildi.
- Jonli sinov 2 ta haqiqiy nuqsonni topdi va tuzatdi: pan filter coefficient sintaksisi; output BT.709 primaries/transfer metadata.
- Yakuniy render PASS: 1920x1080, 25 fps, 100 frames, 4.0 s, H.264/yuv420p, AAC 48 kHz stereo, BT.709.
- FFprobe QC PASS, output SHA-256 receipt bilan mos, barcha 3 source SHA-256 o?zgarmagan, progress 100%. Audio PCM WAV?ga qayta dekodlandi va signal non-silent deb tasdiqlandi (48 kHz stereo, 4 s, RMS 4438.37, peak 6803).
- Natija: `E:\Wedding_Editor_Output\synthetic-validation-20261114-03\synthetic_av_validation.mp4`; receipt shu papkadagi `render-receipts` ichida.
- Birinchi urinishda MP4 yaratilmagan va 01 papkasi bo?sh qolgan; ikkinchi urinishdagi 180,495 baytli partial MP4 02 papkasida saqlangan. Hech narsa o?chirilmagan yoki ustidan yozilmagan.
- Yakuniy tekshiruv: o?zgargan Python fayllari Ruff format check PASS; Ruff `src tests backend`: PASS; Mypy `src backend`: 67 source files, no issues; full suite: 825 passed (GUI window test excluded due to Tcl/Tk session).


## 18. GUI-driven synthetic Auto Montage to RenderJob to MP4 to QC - 2026-11-14

- Added a real-Tk interaction regression in tests/unit/test_gui_render_flow.py: successful auto result enables the protected RenderJob action, confirmation is required, progress is delivered, and completion updates the preview/status state.
- The complete test suite passes: 874 passed. Ruff check passes; Ruff format check passes for the new GUI-flow test; mypy passes for 67 source files.
- A separate real Tk GUI session was run against newly generated synthetic-only media: 8-second 640x360/25 FPS H.264 plus AAC original audio, and 8-second WAV music. The social_reels profile outputs 1080x1920 at 30 FPS.
- GUI Auto Montage completed: one video, one detected scene, one selected shot, music found, RenderJob manifest ready. The first render exposed that the filtergraph compared source and sequence frame counts as equal even when their FPS differed.
- Fixed src/wedding_editor/render/filtergraph.py to convert native source-frame duration to sequence-frame duration with rational Fraction arithmetic and half-up rounding. Added 25 to 30 FPS pass and true duration-mismatch rejection tests. Updated filtergraph, adapter and architecture contracts.
- Before each existing-file edit, a backup was created under backups/fps-timebase-fix-20261114-2351/; SHA-256 hashes were verified against the originals.
- The first failed GUI render output was left untouched and no receipt was created. The follow-up successful render evidence and source-hash verification are recorded in the next section.
- Premiere was not launched; no user media or .prproj files were accessed or modified.


## 19. GUI-driven synthetic end-to-end render PASS - 2026-11-14

- Follow-up run completed the actual GUI workflow from Auto Montage through RenderJob manifest, final-render confirmation, pinned FFmpeg execution, progress, FFprobe QC and success receipt.
- Synthetic inputs only: 8-second 640x360 H.264/AAC video at 25 FPS and 8-second 48 kHz stereo WAV music. Profile social_reels rendered at 1080x1920 and 30 FPS.
- Output: E:\\Wedding_Editor_Output\\gui-e2e-synthetic-20261114-r2\\output\\auto-edit-20261114-235404\\final.mp4; H.264, 240 frames, 8.0 seconds, AAC 48 kHz stereo, 1,890,947 bytes.
- FFprobe QC PASS with no issues. GUI reached 100%. Receipt: E:\\Wedding_Editor_Output\\gui-e2e-synthetic-20261114-r2\\output\\render-receipts\\auto-edit-20261114-235404.json.
- Output SHA-256: 2e5839dd8d5013582388ac409224b9bc9f4de74556160673c84195513fc69cc7; it matches the receipt. Both synthetic source hashes matched before and after render.
- The discovered 25-to-30 FPS duration-conversion defect was corrected using rational Fraction arithmetic and half-up rounding. Regression tests verify valid conversion and reject a true duration mismatch.
- Final validation after the fix: 876 passed; Ruff check PASS; Ruff format PASS for changed Python files; mypy PASS for 67 source files.
- Detailed evidence: docs/gui-synthetic-e2e-validation-20261114.md. The failed first attempt remains preserved, with no cleanup or overwrite.
- No user media, .prproj, Premiere process, or cloud transfer was involved.


## 20. Premiere Bridge command recovery hardening - 2026-11-14

- Python bridge now retains delivered command metadata until an acknowledgement is recorded and exposes authenticated GET /pending for CEP reconnect recovery.
- CEP polling no longer pulls a second command while one is awaiting user action. Reconnecting restores the delivered-but-unacknowledged confirmation prompt.
- If the Premiere host responds but POST /result fails, CEP stores the host response locally and changes the action to Retry result. Retrying posts the existing response without invoking importFcpXml again.
- Added bridge HTTP tests for delivered-command recovery and bearer-token protection. Bridge test file: 15 passed.
- Node syntax check passed. A stubbed CEP host/network harness passed reconnect recovery and verified the import host function is not called a second time when only the result acknowledgement is retried.
- Backup created at backups/premiere-bridge-recovery-20261114-2358/ and original hashes verified before edits.
- No Premiere application was launched, no CEP extension was installed, no .prproj file was opened, and no user media was accessed. Real Premiere validation still requires explicit approval.
- Contract documented in docs/premiere-bridge-contract.md.


## 21. Premiere Bridge recovery validation - 2026-11-14

- After bridge recovery changes, the full suite passed: 878 passed in 31.76 seconds.
- Ruff check passed; Ruff format check passed for the modified bridge Python source and tests; mypy passed for 67 source files.
- Node --check passed for premiere-extension/main.js.
- The CEP stub harness simulated a command delivery, host import response, failed result acknowledgement, panel reconnect, and retry. It confirmed the host import callback ran once only; the retry posted the saved result and cleared the pending state.
- No Premiere application, CEP runtime, user media, or Premiere project was opened. Real Premiere import/relink/sequence verification remains a separately approved test.
