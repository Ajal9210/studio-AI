# 1D.1 — B1 Backup hisoboti

- **Sana / vaqt:** 2026-11-13, 11:07 (mahalliy)
- **Bosqich:** B1 — Backup + tekshiruv
- **Loyiha ildizi:** `D:\Projects\wedding-ai-editor`
- **Backup papkasi:** `D:\Projects\wedding-ai-editor\backups\1D.1-20261113-110722`
- **B0 holati:** PASS (oldingi bosqich)

---

## 1. B1.1 — Backup papkasi

| Ko‘rsatkich | Qiymat |
|---|---|
| Yo‘l | `D:\Projects\wedding-ai-editor\backups\1D.1-20261113-110722` |
| Joylashuv | Loyiha **ichida** (`backups\`) |
| Asl fayllar | Joyida qoldi, hech biri ko‘chirilmadi/o‘chirilmadi |

---

## 2. B1.2 — Nusxalash

Faqat `Copy-Item` ishlatildi. `Move-Item`, `Remove-Item`, `Rename-Item` **chaqirilmadi**.

| # | Nusxa fayli | Hajm (bayt) |
|---|---|---:|
| 1 | `src\wedding_editor\core\runtime_guard.py` | 6 991 |
| 2 | `src\wedding_editor\core\errors.py` | 1 846 |
| 3 | `src\wedding_editor\core\safe_io.py` | 14 491 |
| 4 | `src\wedding_editor\doctor.py` | 6 425 |
| 5 | `src\wedding_editor\cli.py` | 11 337 |
| 6 | `tests\unit\test_runtime_guard.py` | 4 518 |
| 7 | `tests\unit\test_doctor.py` | 4 103 |
| 8 | `tests\unit\test_cli.py` | 6 145 |
| 9 | `tools\ffmpeg\VERSION.lock` | 596 |

**Nusxa fayllar jami:** 9 ta, **56 452 bayt**.

---

## 3. B1.3 — `pre-change-hashes.txt` (asl fayllar)

```
1EF5A9332A9A2BD3DCA34385C37AACB2BA9B72AF2DFA1934C5B176EBF59180E2  6991  src\wedding_editor\core\runtime_guard.py
0631903D198B1C9487C8988EFF3397889F3903770C959C2AEAB527294061AF67  1846  src\wedding_editor\core\errors.py
77CA212F49AC6B3CD2F5FBD71B2E85139F6245F9BD2484BA14A3C609E1348423  14491  src\wedding_editor\core\safe_io.py
B878F97C50A8A610E81235889EB40DB06D491A2373BA2C24C024B531C778656A  6425  src\wedding_editor\doctor.py
3E00E747A8271C526DD686BBE3D80A7FD937A8C08C4B13029025096AEBCCFE52  11337  src\wedding_editor\cli.py
34D91E40565A3DC8A77F5D014E1B100F3A718AF0C4615F4752DB18A200550003  4518  tests\unit\test_runtime_guard.py
69018069D9119DDE9FAC0581AE5A5EE4867F05837DB45C7B2A9DB5A465BB02CE  4103  tests\unit\test_doctor.py
2983D8E78DEC359123DF0D67F42D50A63EB33F4924F725F51B95121F61996807  6145  tests\unit\test_cli.py
BF6DFDD2EB28DAF38A89677167E34234851B5FF13CB1B61948D034BF9C10C2DB  596  tools\ffmpeg\VERSION.lock
```

---

## 4. B1.4 — `MANIFEST.sha256` (backup nusxalari)

`pre-change-hashes.txt` bilan **aynan bir xil** tarkib (931 bayt). Har bir nusxa hash’i asl fayl hash’iga teng.

---

## 5. B1.5–B1.8 — Tekshiruv natijalari

| # | Tekshiruv | Kutilgan | Natija | Holat |
|---|---|---|---|---|
| B1.5 | Nusxalar soni | 9 | **9** | PASS |
| B1.6 | Umumiy hajm (nusxa) | = asl | **56 452** = **56 452** | PASS |
| B1.7 | `pre-change-hashes.txt` ↔ `MANIFEST.sha256` | 0 farq | **0 farq** | PASS |
| B1.8 | B0 snapshot ↔ backup (8 fayl) | 0 farq | **0 farq** | PASS |
| — | `RESTORE.md` mavjud | HA | **HA** (1 657 bayt) | PASS |

### 5.1 Backup tarkibi (jami 12 fayl)

```
MANIFEST.sha256                    931
pre-change-hashes.txt              931
RESTORE.md                       1 657
src\wedding_editor\cli.py       11 337
src\wedding_editor\doctor.py     6 425
src\wedding_editor\core\errors.py        1 846
src\wedding_editor\core\runtime_guard.py 6 991
src\wedding_editor\core\safe_io.py      14 491
tests\unit\test_cli.py           6 145
tests\unit\test_doctor.py        4 103
tests\unit\test_runtime_guard.py 4 518
tools\ffmpeg\VERSION.lock          596
```

9 ta nusxa + 3 ta metadata fayl = **12**.

---

## 6. H4 — asl fayllar B1 dan keyin o‘zgarganmi?

B1 tugagach 8 kod faylining SHA-256 qayta hisoblanib, B0 snapshot’i bilan solishtirildi:

| Ko‘rsatkich | Natija |
|---|---|
| Farqlar soni | **0** |

**Xulosa:** asl kod/test fayllari B0 va B1 davomida **umuman o‘zgarmadi**.

---

## 7. B1 da yozilgan fayllar (to‘liq ro‘yxat)

| # | Yo‘l | Tur |
|---|---|---|
| 1 | `backups\1D.1-20261113-110722\src\wedding_editor\core\runtime_guard.py` | yangi nusxa |
| 2 | `backups\1D.1-20261113-110722\src\wedding_editor\core\errors.py` | yangi nusxa |
| 3 | `backups\1D.1-20261113-110722\src\wedding_editor\core\safe_io.py` | yangi nusxa |
| 4 | `backups\1D.1-20261113-110722\src\wedding_editor\doctor.py` | yangi nusxa |
| 5 | `backups\1D.1-20261113-110722\src\wedding_editor\cli.py` | yangi nusxa |
| 6 | `backups\1D.1-20261113-110722\tests\unit\test_runtime_guard.py` | yangi nusxa |
| 7 | `backups\1D.1-20261113-110722\tests\unit\test_doctor.py` | yangi nusxa |
| 8 | `backups\1D.1-20261113-110722\tests\unit\test_cli.py` | yangi nusxa |
| 9 | `backups\1D.1-20261113-110722\tools\ffmpeg\VERSION.lock` | yangi nusxa |
| 10 | `backups\1D.1-20261113-110722\pre-change-hashes.txt` | yangi |
| 11 | `backups\1D.1-20261113-110722\MANIFEST.sha256` | yangi |
| 12 | `backups\1D.1-20261113-110722\RESTORE.md` | yangi |
| 13 | `.pytest-tmp\b0-pre\backup-path.txt` | yangi (backup yo‘li) |
| 14 | `docs\01_backup.md` | yangi (ushbu hisobot) |

**O‘zgarmagan:** `src\**`, `tests\**`, `tools\ffmpeg\bin\**`, `VERSION.lock`, `configs\**`, `pyproject.toml`, `uv.lock`.

---

## 8. Xavfsizlik tekshiruvi

| Tekshiruv | Natija |
|---|---|
| Asl media ochildimi | **YO‘Q** |
| `F:\Transfer_Abdulloh` ga murojaat | **YO‘Q** |
| Asl fayllarga yozish/o‘chirish/ko‘chirish/nomlash | **YO‘Q** |
| Faqat `Copy-Item` ishlatilganmi | **HA** |
| Loyihadan tashqarida yozilgan fayl | **YO‘Q** |
| `git` buyrug‘i | **YO‘Q** |
| Tarmoq buyrug‘i | **YO‘Q** |
| Backup o‘chirilgan/ko‘chirilganmi | **YO‘Q** |

---

## 9. Xulosa

| Bo‘lim | Holat |
|---|---|
| B1.1 Backup papkasi | PASS |
| B1.2 Nusxalash (9 fayl) | PASS |
| B1.3 Asl hash’lar | PASS |
| B1.4 Backup manifest | PASS |
| B1.5 Soni 9/9 | PASS |
| B1.6 Hajm teng (56 452) | PASS |
| B1.7 SHA-256 mos (0 farq) | PASS |
| B1.8 B0 ↔ backup mos (0 farq) | PASS |
| H4 post-B1 (0 farq) | PASS |

# **B1 — PASS**

**Rollback tayyor:** `backups\1D.1-20261113-110722\` + `RESTORE.md`.

**Keyingi qadam:** B2 (V4/V5 — pinned hash va version pinning) **boshlanmaydi**, alohida tasdiq kutiladi.
