# 1D.1 — B0 Baseline hisoboti

- **Sana / vaqt:** 2026-11-13, 11:06 (mahalliy)
- **Bosqich:** B0 — Baseline (kod o‘zgarmaydi)
- **Loyiha ildizi:** `D:\Projects\wedding-ai-editor`
- **Python:** 3.12.16 (`.venv\Scripts\python.exe`)
- **`PYTHONDONTWRITEBYTECODE=1`:** yoqilgan (`.pyc` yozilmasligi uchun)
- **Git:** loyiha git repo **emas** (`Test-Path .git` → `False`); hech qanday `git` buyrug‘i ishlatilmadi

---

## 1. B0.1 — Git holati

| Tekshiruv | Natija |
|---|---|
| `Test-Path .git` | `False` |

**Xulosa:** PASS — git umuman chaqirilmadi, `reset`/`clean`/`checkout`/`restore` xavfi yo‘q.

---

## 2. B0.2 — Ish papkalari

Yaratildi (faqat loyiha ichida):

| Yo‘l | Maqsad |
|---|---|
| `D:\Projects\wedding-ai-editor\.pytest-tmp\b0-pre\` | B0 artefaktlari |
| `...\.pytest-tmp\b0-pre\doctor-source\` | sintetik manba (bo‘sh) |
| `...\.pytest-tmp\b0-pre\doctor-output\` | sintetik output |
| `D:\Projects\wedding-ai-editor\docs\` | hisobotlar |

---

## 3. B0.3 — H4: 8 kod faylining SHA-256 snapshot’i

Fayl: `.pytest-tmp\b0-pre\file-hashes.txt`

| SHA-256 | Hajm (bayt) | Fayl |
|---|---:|---|
| `1EF5A9332A9A2BD3DCA34385C37AACB2BA9B72AF2DFA1934C5B176EBF59180E2` | 6991 | `src\wedding_editor\core\runtime_guard.py` |
| `0631903D198B1C9487C8988EFF3397889F3903770C959C2AEAB527294061AF67` | 1846 | `src\wedding_editor\core\errors.py` |
| `77CA212F49AC6B3CD2F5FBD71B2E85139F6245F9BD2484BA14A3C609E1348423` | 14491 | `src\wedding_editor\core\safe_io.py` |
| `B878F97C50A8A610E81235889EB40DB06D491A2373BA2C24C024B531C778656A` | 6425 | `src\wedding_editor\doctor.py` |
| `3E00E747A8271C526DD686BBE3D80A7FD937A8C08C4B13029025096AEBCCFE52` | 11337 | `src\wedding_editor\cli.py` |
| `34D91E40565A3DC8A77F5D014E1B100F3A718AF0C4615F4752DB18A200550003` | 4518 | `tests\unit\test_runtime_guard.py` |
| `69018069D9119DDE9FAC0581AE5A5EE4867F05837DB45C7B2A9DB5A465BB02CE` | 4103 | `tests\unit\test_doctor.py` |
| `2983D8E78DEC359123DF0D67F42D50A63EB33F4924F725F51B95121F61996807` | 6145 | `tests\unit\test_cli.py` |

---

## 4. B0.4 — H1/H2: real media havolalari skani

Fayl: `.pytest-tmp\b0-pre\media-scan.txt`

Qidirilgan patternlar (`src\**\*.py`, `tests\**\*.py`):

```
F:\
Transfer_Abdulloh
.prproj
```

| Natija | Qiymat |
|---|---|
| Topilgan mosliklar | **0** |

**Xulosa:** PASS — kod va testlarda real media yo‘liga birorta havola yo‘q.

---

## 5. B0.5 — Pinned binarlar SHA-256 (read-only)

| Binar | Hajm (bayt) | SHA-256 | `VERSION.lock` bilan |
|---|---:|---|---|
| `tools\ffmpeg\bin\ffmpeg.exe` | 105 423 872 | `3256173F3F8BFFD7DF12227C68ADF68025EDB1832273A9530688A7BB1ED8EDEC` | **MOS** |
| `tools\ffmpeg\bin\ffprobe.exe` | 105 221 120 | `F0D36ECBBDD3BCFAC3EFA078C96C7271C2E68B3810595552AC3B7F17E9A65C52` | **MOS** |

`VERSION.lock` sarlavhasi: `version: 9.0.2-essentials_build`, `pinned_at_utc: 2026-11-13`.

**Xulosa:** PASS — ikkala binar lock bilan aynan mos.

> Eslatma: `protect pinned-verify` buyrug‘i hali mavjud emas (u B2 da qo‘shiladi), shuning uchun bu tekshiruv `Get-FileHash` bilan bajarildi.

---

## 6. B0.6 — Sintetik doctor config

Fayl: `.pytest-tmp\b0-pre\doctor-config.yaml`

```yaml
project_root: D:\Projects\wedding-ai-editor
source_roots:
  - D:\Projects\wedding-ai-editor\.pytest-tmp\b0-pre\doctor-source
output_root: D:\Projects\wedding-ai-editor\.pytest-tmp\b0-pre\doctor-output
```

Real media yo‘li (`F:\...`) **kiritilmagan**.

---

## 7. B0.7 — Darvozalar

### 7.1 pytest

```
.\.venv\Scripts\python.exe -m pytest -q --cov=wedding_editor --cov-report=term-missing --basetemp=.pytest-tmp\s0-tmp -p no:cacheprovider
```

| Ko‘rsatkich | Natija | Kutilgan | Holat |
|---|---|---|---|
| Testlar | **221 passed** | 221 passed | PASS |
| Jami coverage | **87.17%** | ≥ 85% | PASS |
| `runtime_guard.py` | 57% | (B2–B5 da ko‘tariladi) | — |
| Vaqt | 8.30 s | — | — |

### 7.2 ruff check

```
All checks passed!   exit=0
```

### 7.3 ruff format --check

```
29 files already formatted   exit=0
```

### 7.4 mypy --strict src

```
Success: no issues found in 16 source files   exit=0
```

### 7.5 wedding-editor config

```
exit=0
```
Standart konfiguratsiya JSON ko‘rinishida chiqdi (`project_root`, `export.nle=premiere` va h.k.).

### 7.6 doctor (sintetik config)

```
exit=0
```

| # | Tekshiruv | Holat | Natija |
|---|---|---|---|
| 1 | OS | OK | Windows 10 |
| 2 | Python | OK | 3.12.16 |
| 3 | FFmpeg | OK | 9.0.2-essentials_build-www.gyan.dev |
| 4 | FFprobe | OK | 9.0.2-essentials_build-www.gyan.dev |
| 5 | Kutubxonalar | OK | 15 ta modul |
| 6 | Disk | OK | 213.3 GB bo‘sh (D:) |
| 7 | Premiere Pro | OK | Adobe Premiere Pro 2023 |
| 8 | Himoya siyosati | OK | 1 manba, `id=c69cc83eb353` |
| 9 | Output ildizi | OK | `...\.pytest-tmp\b0-pre\doctor-output` |

**9/9 OK**, `Hammasi joyida.`

---

## 8. B0.8 — H4 post-check: kod o‘zgarganmi?

`Compare-Object` (`file-hashes.txt` ↔ `file-hashes-after.txt`):

| Ko‘rsatkich | Natija |
|---|---|
| Farqlar soni | **0** |

`__pycache__` holati:

| Papka | Fayl soni | Eng yangi `.pyc` |
|---|---:|---|
| `src\wedding_editor\__pycache__` | 4 | 2026-11-13 06:04:43 |
| `src\wedding_editor\core\__pycache__` | 12 | 2026-11-13 06:07:11 |
| `tests\unit\__pycache__` | 12 | 2026-11-13 06:05:55 |

Barcha `.pyc` fayllar B0 boshlanishidan **~5 soat oldin** yozilgan — B0 davomida **yangi bytecode yozilmagan**.

---

## 9. B0 da yozilgan fayllar (to‘liq ro‘yxat)

| # | Yo‘l | Tur |
|---|---|---|
| 1 | `.pytest-tmp\b0-pre\file-hashes.txt` | yangi |
| 2 | `.pytest-tmp\b0-pre\file-hashes-after.txt` | yangi |
| 3 | `.pytest-tmp\b0-pre\media-scan.txt` | yangi |
| 4 | `.pytest-tmp\b0-pre\doctor-config.yaml` | yangi |
| 5 | `.pytest-tmp\b0-pre\doctor-source\` | yangi papka (bo‘sh) |
| 6 | `.pytest-tmp\b0-pre\doctor-output\` | yangi papka (bo‘sh) |
| 7 | `.pytest-tmp\s0-tmp\` | pytest basetemp |
| 8 | `.coverage` | qayta yozildi |
| 9 | `.ruff_cache\` | qayta yozildi |
| 10 | `.mypy_cache\` | qayta yozildi |
| 11 | `docs\00_baseline.md` | yangi (ushbu hisobot) |

**O‘zgarmagan:** `src\**`, `tests\**`, `tools\ffmpeg\bin\**`, `tools\ffmpeg\VERSION.lock`, `configs\**`, `pyproject.toml`, `uv.lock`.

---

## 10. Xavfsizlik tekshiruvi

| Tekshiruv | Natija |
|---|---|
| Asl media ochildimi | **YO‘Q** |
| `F:\Transfer_Abdulloh` ga murojaat | **YO‘Q** |
| Real media yo‘li kod/testlarda bormi | **YO‘Q** (0 moslik) |
| Loyihadan tashqarida yozilgan fayl | **YO‘Q** |
| Kod/test fayllari o‘zgarganmi | **YO‘Q** (0 farq) |
| `git` buyrug‘i ishlatilganmi | **YO‘Q** |
| `Remove-Item`/`Move-Item`/`Rename-Item` | **YO‘Q** |
| Tarmoq buyrug‘i | **YO‘Q** |

---

## 11. Xulosa

| Bo‘lim | Holat |
|---|---|
| B0.1 Git | PASS |
| B0.2 Papkalar | PASS |
| B0.3 Hash snapshot | PASS |
| B0.4 Media skan | PASS |
| B0.5 Pinned hash | PASS |
| B0.6 Sintetik config | PASS |
| B0.7 Darvozalar | PASS (pytest 221, coverage 87.17%, ruff/format/mypy/doctor exit 0) |
| B0.8 H4 post-check | PASS (0 farq) |

# **B0 — PASS**

**Keyingi qadam:** B1 (backup + 9 fayl soni/hajm/SHA-256 tekshiruvi). B0 PASS bo‘lgani uchun B1 ga o‘tishga ruxsat bor. B1 PASS bo‘lmasa — jarayon to‘xtaydi.

> **Tarixiy qayd:** yuqoridagi B0 natijalari 2026-11-13 dagi dastlabki holatni aks ettiradi.
> 2026-11-14 dagi eng so?nggi tekshiruv natijalari quyidagi 12-bo?limda.

---

## 12. 2026-11-14 ? A1?A4: joriy sifat darvozasi

**Tekshiruv muhiti:** Windows 10, Python 3.12.16, `.venv`; faqat sintetik test ma?lumotlari.

### 12.1 Yakuniy natijalar

| Darvoza | Buyruq / mezon | Natija | Holat |
|---|---|---:|---|
| Testlar + coverage | `python -m pytest --cov --cov-report=term -q` | **579 passed**, runtime not recorded in supplied report | PASS |
| Coverage | `fail_under = 85`; `wedding_editor` + `backend` | **90.61%** | PASS |
| Ruff | `ruff check src tests backend` | All checks passed | PASS |
| Mypy | `mypy src backend` | 49 source files, 0 errors | PASS |

**Yakuniy xulosa:** to?rtta sifat darvozasi ham bitta yakuniy tekshiruv ketma-ketligida `exit code 0` bilan tugadi.

### 12.2 Coverage konfiguratsiyasi

`pyproject.toml` dagi `[tool.coverage.run] source` quyidagicha yangilandi:

```toml
source = ["wedding_editor", "backend"]
```

Shu sababli 90.61% natija ilova kodi va backend kodini birgalikda qamrab oladi.
`COVERAGE_FILE` `%TEMP%` ichidagi alohida faylga yo?naltirildi; loyiha ildizidagi
oldingi `.coverage` fayliga tegilmadi.

### 12.3 Yangi va kuchaytirilgan testlar

- `tests/unit/test_analysis_coverage_paths.py` ? sahna tahlili, sifat baholash, audio-sync va manba/output siyosatining sintetik sinovlari.
- `tests/unit/test_gui_preview_coverage_paths.py` ? preview pipeline uchun FFprobe/FFmpeg natijalari mock qilinadigan sinovlar; haqiqiy media yoki FFmpeg render ishlatilmagan.
- `tests/unit/test_gui_window.py` ? GUI oynasi va callback yo?llari uchun displeysiz testlar.
- `tests/unit/test_v4_pinned_hash.py` va `src/wedding_editor/core/pinned_tools.py` ? Ruff/mypy darvozasidagi aniqlangan muammolar tuzatildi.

### 12.4 O?zgartirilgan / yaratilgan fayllar

| Fayl | Amal |
|---|---|
| `src/wedding_editor/core/pinned_tools.py` | A1 tuzatish |
| `tests/unit/test_v4_pinned_hash.py` | A1 test/lint tuzatish |
| `pyproject.toml` | backend coverage manbaga qo?shildi |
| `tests/unit/test_analysis_coverage_paths.py` | yangi sintetik testlar |
| `tests/unit/test_gui_preview_coverage_paths.py` | yangi sintetik GUI preview testlari |
| `tests/unit/test_gui_window.py` | GUI testlari va Ruff formatlash |
| `docs/00_baseline.md` | ushbu joriy natijalar qo?shildi |

Tegilgan mavjud fayllar uchun o?zgarishdan oldin backup yaratildi va SHA-256 mosligi tekshirildi.

### 12.5 Xavfsizlik va cheklovlar

- Asl foto/video/audio arxivlari va `F:\Transfer_Abdulloh` ochilmadi.
- Premiere Pro, `.prproj` loyihalari va real render jarayoni ishlatilmadi.
- Tarmoq orqali media yoki loyiha fayli yuborilmadi.
- Testlar sintetik fayllar, vaqtinchalik papkalar va mock tashqi vositalar bilan bajarildi.
- Git repository mavjud emas; shu sababli Git diff mavjud emas. O?zgarishlar backup va SHA-256 izlari orqali qayd qilindi.

**Holat:** A1–A4 sifat darvozasi — **PASS**. Bu natija keyinchalik quyidagi 13-bo'limda Studio AI 1.0 ekotizimi sifatida to'liq yakunlandi.

---

## 13. 2026-12-10 — Studio AI 1.0 yakuniy ekotizim holati

- **Desktop + AI Core (`src/wedding_editor/`):**
  - 8 ta ijodiy profil (`wedding`, `commercial`, `product`, `social`, `automotive`, `motion`, `event`, `custom`).
  - `HybridCreativeMemory`, `ModelRouter` (Adaptive Control) va `EditPreservation` (`merge_with_preserved_edits`) pipeline, orchestration, CLI va Tkinter GUI'ga ulandi.
  - Persistent pairing token va `/sequence-snapshot` endpointiga ega `PremiereBridge` v3 hamda kengaytirilgan CEP panel (`premiere-extension/`).
  - Xavfsiz `UpdateManager` (Ed25519 + SHA-256 staging, atomik `install_staged_component` va `rollback_last_install`).
- **Litsenziya va Billing kontrakti (`licensing/` + `backend/licensing/`):**
  - **3 kunlik trial**, asosiy **3 ta funksiya sloti**, qo'shimcha 3 tadan **12 tagacha slot**, **$19 yillik tarif** va **AI kreditlari carry-over**.
- **Cloud API (`cloud/` + PostgreSQL):**
  - FastAPI + SQLAlchemy 2.0 + `cloud/sql/001_initial.sql`: ro'yxatdan o'tish/kirish, Google OAuth2, email verification, parolni tiklash, logout, 3 kunlik trial, HMAC payment webhook, AI routing, Owner/Staff RBAC, release boshqaruvi (`cloud/Dockerfile`, `docker-compose.yml`, `cloud/tests/test_cloud_api.py`).
- **Web ekotizimi (`web/`):**
  - 12 ta Next.js sahifasi (Home, Products, Pricing, Auth, Cabinet, Licenses, Devices, Downloads, Support, AI Workspace, Owner Admin, Staff Admin) va `web/Dockerfile`.
- **Installer va CI (`installer/`, `.github/workflows/ci.yml`):**
  - PyInstaller + Inno Setup (`studio_ai.spec`, `studio_ai_setup.iss`, `build_release.ps1`), Adobe CEP o'rnatuvchi (`install_cep_panel.ps1`) va sintetik E2E tekshiruv (`tools/synthetic_e2e_verify.py`).

