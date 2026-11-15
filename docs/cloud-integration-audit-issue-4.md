# Cloud API, Web va Desktop integratsiyasi auditi (Issue #4)

- Sana: 2026-11-15
- Branch: `work/opencode-integration-audit`
- Rollback nuqtasi (audit boshlangan HEAD): `e016dd9`
- Doira: `cloud-api/`, `web/src/`, `src/wedding_editor/cloud/`, ularga tegishli testlar va hujjatlar
- Rejim: faqat o'qish + yangi test/hisobot fayllari. Mavjud kod fayllari **o'zgartirilmadi**, shuning uchun backup talab qilinmadi.
- Real media, Premiere, to'lov, production server yoki tashqi AI xizmati **ishlatilmadi**.

## 0. Muhim cheklovlar

| Cheklov | Sabab | Natija |
|---|---|---|
| Issue #4 ning GitHub matni o'qilmadi | `gh` CLI o'rnatilmagan, API/sahifa 404 qaytardi | Audit doirasi foydalanuvchi prompti + repo hujjatlari asosida belgilandi |
| `cloud-api/tests/` dastlab ishga tushirilmadi | `cloud-api/requirements.txt` dependency'lari (SQLAlchemy, argon2-cffi, Authlib, email-validator) `.venv` da ham, global Python'da ham yo'q edi | Keyinchalik foydalanuvchi ruxsati bilan **vaqtinchalik venv**'da (`%TEMP%\opencode\cloud-api-venv`) o'rnatildi va suite ishga tushirildi — N1 **VERIFIED** (4.1 va 10-bo'limlar) |
| Brauzer xatti-harakati (cookie SameSite, CORS) tekshirilmadi | `web/node_modules` yo'q, Next.js dev server ishga tushirilmadi | F10 **NOT VERIFIED** (kod dalili bor, brauzer dalili yo'q) |
| Production muhit sinovi yo'q | Xavfsizlik qoidalari taqiqlaydi | Production-specific xulq statik tahlil bilan cheklandi |

Tasdiqlangan ish muhiti: Python 3.12.16 (`.venv`), pytest 9.x, ruff 0.14.x. Root pytest `cloud-api/` ni collect qilmaydi (`pyproject.toml`: `testpaths = ["tests"]`), shuning uchun u yerdagi testlar asosiy suite'ni buzmaydi. Cloud API runtime suite alohida **vaqtinchalik** venv'da yuritiladi (`%TEMP%\opencode\cloud-api-venv`, 4.1-bo'lim).

## 1. Xulosa

- **PASS**: 13 ta himoya empirik yoki statik dalil bilan tasdiqlandi.
- **FAIL**: 16 ta nuqson topildi (3 HIGH, 7 MEDIUM, 6 LOW).
- **NOT VERIFIED**: 2 ta jihat (brauzer cookie/CORS, production deploy). Cloud API runtime (N1) keyinchalik vaqtinchalik venv'da **VERIFIED** qilindi.

Eng muhim xulosa: **"Cloud faqat metadata oladi, media yo'li chiqmaydi" degan va'da to'liq bajarilmagan.** Audit paytida bir nechta mustaqil bypass mavjud edi (camelCase kalitlar, UNC/file URI, relative yo'llar, oddiy fayl nomi). **F1-F4 `work/opencode-fix-metadata` branchida tuzatildi** (9 va 11-bo'limlar), qolgan 12 nuqson ochiq. Server ko'p holatda ikkinchi qatlam bo'lib ushlaydi, lekin desktop connector'ning o'zi ham mustaqil himoyalanishi shart, chunki u boshqa/kelajakdagi backend bilan ham ishlashi mumkin.

## 2. Topilmalar

Severity: **HIGH** = maxfiylik va'zasini buzadi yoki hisobni himoyasiz qoldiradi; **MEDIUM** = noto'g'ri xatti-harakat yoki himoya zaifligi; **LOW** = gigiena/robustlik.

### F1 — HIGH — Desktop connector UNC va `file:///` yo'llarini o'tkazadi

- **HOLAT: TUZATILDI** — `connector.py` endi `LOCAL_PATH_PATTERN.search` ishlatadi va `file:`, UNC (`\\server`), drive-letter, POSIX home/system, `./`, `../`, `~/` hamda media fayl kengaytmalarini ushlaydi. Testlar oddiy PASS'ga aylantirildi.
- Dalil (audit paytida): `src/wedding_editor/cloud/connector.py:252-256`. Regex `^(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|home|mnt|Volumes)/)` `re.match` bilan **boshidan** bog'langan va `\\server\share\x.mp4` (ikkita backslash) hamda `file:///C:/...` ni ushlamaydi.
- Empirik: `_metadata_only({"note": "\\\\server\\share\\clip.mp4"})` → **ALLOWED**; `{"note": "file:///C:/Media/clip.mp4"}` → **ALLOWED**.
- Server tomoni bu ikkalasini ushlaydi (`cloud-api/app/api/tasks.py:22` `re.search` ishlatadi), ya'ni hozirgi juftlikda oxirgi to'siq bor. Lekin himoya ikki qatlamli bo'lishi kerak: connector mustaqil ishlatiladi va server versiyasi farq qilishi mumkin.
- Test: `tests/unit/test_cloud_integration_audit.py::test_connector_blocks_unc_share_path`, `::test_connector_blocks_file_uri` (strict xfail).
- Tavsiya: connector'da `^` anchor'ni olib tashlab `search` ishlatish, `file:`/`\\\\`/`~`/`./`/`../` ni aniq bloklash; server bilan **bitta umumiy** validatsiya moduli.

### F2 — HIGH — camelCase va suffiksli kalitlar bloklistni chetlab o'tadi

- **HOLAT: TUZATILDI** — ikkala tomon `_normalize_metadata_key` bilan camelCase/PascalCase'ni `snake_case`ga keltiradi (`filePath` → `file_path`), so'ng aniq bloklist va `_path`/`_file`/`_filename`/`_uri`/`_directory`/`_folder`/`_bytes` suffikslari tekshiriladi. `file_size` kabi xavfsiz kalitlar o'tadi (regressiya testi bor).
- Dalil (audit paytida): Desktop: `connector.py:218-232` bloklist + `:241` `clean_key.lower() in forbidden`. `filePath` → `filepath` ≠ `file_path` → **ALLOWED**.
- Server: `tasks.py:30-32` `re.sub(r"[^a-z0-9]+", "_", key.lower())` `filePath` ni `filepath` ga aylantiradi, `FORBIDDEN_OPTION_KEYS` (`tasks.py:16-21`) esa `file_path` ni kutadi → **ALLOWED**.
- Empirik (ikkala tomon): `filePath`, `sourcePath`, `Path`, `outputPath`, `localPath` — hammasi o'tadi; `fileName`/`file_name` bloklanadi.
- Test: 6 ta strict xfail (`test_connector_blocks_camel_case_file_keys`, `test_server_blocks_camel_case_file_keys`).
- Tavsiya: kalitni **allowlist** qilish (`task_type`, `profile`, `prompt`, `options`, `result`, `summary`, `score`, ...) yoki camelCase'ni snake_case'ga aylantiruvchi normalizatsiya (`re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()`).

### F3 — MEDIUM — Relative, `~/` va yalang'och fayl nomi metama'lumot sifatida o'tadi

- **HOLAT: TUZATILDI** — desktop va server bir xil qoidani qo'llaydi: `./`, `../`, `~/`, yo'l ajratgichlari va media/hujjat kengaytmalari (`mp4`, `mov`, `mxf`, `wav`, `prproj`, `aep`, `jpg`, ...) bloklanadi. Web URL (`https://...`) va oddiy matn o'tadi.
- Dalil (audit paytida): Desktop: `connector.py:252-256`; server: `tasks.py:22`.
- Empirik: `./relative/clip.mp4`, `../clips/a.mp4`, `~/Videos/a.mp4`, `clip.mp4` — ikkala tomonda **ALLOWED**.
- Hujjat talabi: `docs/cloud-connector-api-contract.md:36` — "They must not contain absolute paths, **filenames**, media bytes...".
- Test: `test_connector_blocks_relative_and_home_paths`, `test_server_blocks_relative_and_home_paths` (strict xfail).
- Tavsiya: fayl kengaytmalari + yo'l ajratgichlari uchun alohida qoida; `prompt`/`result` maydonlarida fayl nomini aniqlash (masalan `\.(mp4|mov|mxf|wav|prproj)\b`) va user review'ga yuborish.

### F4 — HIGH — Rate limiting umuman yo'q

- **HOLAT: TUZATILDI** — `cloud-api/app/core/ratelimit.py` qo'shildi (sliding window, 429 + `Retry-After`); login/desktop-login 5 muvaffaqiyatsiz urinish/15 daqiqa (IP + hisob), qurilma ro'yxati 60/min, heartbeat 240/min, vazifa yaratish 60/min. Runtime va statik xfail'lar oddiy PASS testga aylantirildi.
- Dalil (audit paytida): `cloud-api/app/` da `slowapi`/`Limiter`/`rate_limit`/`RateLimit` topilmadi (statik skan).
- Talab: `docs/cloud-connector-api-contract.md` "Security requirements" — qurilma ro'yxati, heartbeat va vazifa yaratish uchun rate limit.
- Ta'sir: `POST /auth/login` (`auth.py:198-210`) va `POST /auth/desktop/login` (`auth.py:232-249`) cheksiz parol urinishlariga ochiq; argon2 hisoblash CPU DoS vektori ham.
- Test: `test_api_enforces_rate_limit`, `test_rate_limits_are_wired_into_sensitive_routes` (statik), `...::test_repeated_login_failures_are_rate_limited`, `...::test_successful_login_clears_failed_attempts`, `...::test_failed_logins_for_one_account_do_not_block_another` (runtime).
- Tuzatish tafsiloti: 9.1 va 11-bo'limlar.

### F5 — MEDIUM — Terminal holatdagi vazifani bekor qilish "muvaffaqiyatli" deb qaytadi

- Dalil: `cloud-api/app/api/tasks.py:281-287`. `queued` → `cancelled`, `running` → `cancel_requested`, **boshqa har qanday holat** uchun hech narsa o'zgarmaydi, lekin javob baribir `200 {"cancel_requested": true}`.
- Ta'sir: web (`web/src/app/devices/page.tsx:91-99`) foydalanuvchiga "so'rov yuborildi" deydi, aslida hech narsa bo'lmagan; `completed`/`failed`/`cancelled` holatlarida ham.
- Test: `test_cancel_rejects_terminal_task_state` (static xfail), `cloud-api/tests/test_integration_audit.py::test_cancel_terminal_task_returns_conflict`.
- Tavsiya: `409` + `{"cancel_requested": false, "reason": "<status>"}`.

### F6 — MEDIUM — `GET /licenses/me` DB'ga yozadi

- Dalil: `cloud-api/app/api/licenses.py:19-27` (`db.add`, `db.flush`) va `:47-60` (`db.commit()` GET ichida).
- Ta'sir: GET idempotent emas; parallel so'rovlarda `Subscription` dublikatlari (unikal cheklov yo'q), kesh/proxy semantikasi buziladi, monitoring'da "yozuv" shovqini.
- Test: `test_get_license_does_not_mutate_database` (static xfail), `cloud-api/tests/test_integration_audit.py::test_get_license_does_not_write_to_database` (runtime xfail, subscription'siz hisob bilan).
- Tavsiya: `Subscription` yozuvini ro'yxatdan o'tishda (`auth.py:159`) yaratish, GET'da faqat o'qish + `user_id` bo'yicha unikal cheklov.

### F7 — MEDIUM — Email tasdiqlash login'da majburlanmaydi, production'da yuborish o'chirilgan

- Dalil: `auth.py:166-175` javobda `"required": true, "delivery": "disabled"`; `auth.py:198-210` login faqat parolni tekshiradi, `email_verified_at` ga qaramaydi.
- Ta'sir: tasdiqlanmagan hisob to'liq ishlaydi; Google OAuth yo'lida esa tasdiqlash talab qilinadi (`auth.py:115-116`) — nomuvofiq siyosat.
- Test: `test_login_requires_verified_email_when_verification_required` (static xfail), `...::test_login_requires_verified_email` (runtime xfail).
- Tavsiya: siyosatni aniqlang (majburiy yoki yo'q) va ikkala yo'lda bir xil qo'llang; yuborish provayderi tanlanmaguncha register javobida buni aniq "feature off" deb belgilang.

### F8 — MEDIUM — Development verification token `production`dan boshqa har qanday muhitda ochiladi

- Dalil: `auth.py:174-175` `if get_settings().environment != "production": response["development_verification_token"] = raw`.
- Ta'sir: `staging`, `test`, `preview` kabi muhitlarda email tasdiqlash tokeni API javobida ochiq matnda qaytadi — hisobni egallash vektori.
- Test: `test_verification_token_only_in_explicit_development` (static xfail), `...::test_register_does_not_leak_token_in_staging` (runtime xfail).
- Tavsiya: `== "development"` shartiga o'zgartirish yoki alohida `ALLOW_DEV_TOKENS` flagi (default `false`).

### F9 — MEDIUM — Production `DATABASE_URL` startup'da emas, birinchi so'rovda tekshiriladi

- Dalil: `cloud-api/app/core/database.py:13-16` tekshiruv `get_engine()` ichida (lazy, `@lru_cache`); `cloud-api/app/main.py:33-40` startup faqat `SESSION_SECRET_KEY` va Google juftligini tekshiradi.
- Ta'sir: noto'g'ri konfiguratsiya bilan deploy "muvaffaqiyatli" ko'rinadi, health check o'tadi, keyin birinchi DB so'rovida 500.
- Test: `test_startup_validates_production_database_url` (static xfail).
- Tavsiya: startup'da `get_engine()` ni chaqirish yoki `DATABASE_URL` mavjudligini aniq tekshirish; health endpoint'ga DB probe qo'shish.

### F10 — MEDIUM (NOT VERIFIED) — `SameSite=Strict` cookie + cross-origin web/API

- Dalil: `auth.py:69-75` `samesite="strict"`, `path="/api/v1"`, `secure` faqat production'da; web API manzili `web/src/app/account/page.tsx:6` va `web/src/app/devices/page.tsx:7` default `http://127.0.0.1:8000`; `web/next.config.ts:3-15` da proxy/rewrite yo'q; CORS ikkala origin'ga ruxsat beradi (`config.py:10`).
- Muammo: foydalanuvchi odatda `http://localhost:3000` ni ochadi, API esa `http://127.0.0.1:8000` — bu **cross-site**. `SameSite=Strict` cookie bunday so'rovda yuborilmaydi, natijada login "muvaffaqiyatli" ko'rinib, keyingi `/auth/me` 401 bo'ladi.
- Holat: **brauzerda tasdiqlanmadi** (node_modules yo'q). Kod dalili aniq, xatti-harakat NOT VERIFIED.
- Test: `test_web_serves_api_from_same_origin`, `test_web_default_api_origin_matches_page_origin_policy` (static xfail).
- Tavsiya: Next.js `rewrites` bilan `/api/v1/:path*` → backend (same-origin), yoki `NEXT_PUBLIC_VANTA_API_URL` ni sahifa origin'i bilan majburan moslashtirish; `SameSite=Lax` + CSRF token varianti ham ko'rib chiqilsin.

### F11 — LOW — Qurilmani bekor qilish (revoke) endpoint'i yo'q

- Dalil: `cloud-api/app/api/devices.py:49-106` faqat `register`, `heartbeat`, `list`. `CloudTask`/`Device` modellari mavjud, lekin revoke yo'q.
- Ta'sir: yo'qolgan/o'g'irlangan qurilma bearer tokenini foydalanuvchi bekor qila olmaydi; `desktop/login` har safar 12 soatlik yangi sessiya beradi (`auth.py:239-241`).
- Test: `test_device_revocation_endpoint_exists` (static xfail).
- Tavsiya: `DELETE /devices/{device_id}` + shu qurilmaga bog'langan `UserSession` larni revoke qilish.

### F12 — LOW — Bearer sessiya qurilmaga bog'lanmagan

- Dalil: `auth.py:232-249` `desktop/login` `device_id` qabul qilmaydi; `tasks.py:203-206`, `234-236` qurilma tekshiruvi faqat `complete`/`fail` da.
- Ta'sir: token o'g'irlansa, istalgan qurilmadan hisob vazifalari o'qiladi (yozish uchun `device_id` kerak).
- Test: bilvosita `cloud-api/tests/test_integration_audit.py::test_desktop_login_bearer_token_works_without_cookie`.
- Tavsiya: `desktop/login` da `device_id` ni majburiy qilish va sessiyani `device_id` ga bog'lash.

### F13 — LOW — `SESSION_SECRET_KEY` hech narsani imzolamaydi

- Dalil: `cloud-api/app/core/config.py:11` default qiymat; `main.py:36` faqat production'da default emasligini tekshiradi. Kodda boshqa ishlatilishi yo'q.
- Ta'sir: sozlama xavfsizlik hissi beradi, lekin cookie Imzolanmagan (opaque random token DB'da hash bilan saqlanadi — bu o'zi xavfsiz, lekin nom chalkash).
- Tavsiya: yo nomini `REQUIRE_UNIQUE_SECRET` kabi aniqlashtirish, yo cookie'ni `itsdangerous` bilan imzolash (dependency allaqachon `requirements.txt:11` da).

### F14 — LOW — `from_environment` noto'g'ri qiymatda `ValueError` beradi

- Dalil: `connector.py:38` `float(os.environ.get(..., "12"))`.
- Ta'sir: GUI/CLI `CloudConnectorError` o'rniga `ValueError` oladi → umumiy xato oynasi yoki crash; foydalanuvchiga tushunarli xabar chiqmaydi.
- Test: `test_config_invalid_timeout_env_fails_with_safe_error` (strict xfail).
- Tavsiya: `try/except ValueError` bilan `CloudConnectorError("Cloud timeout sozlamasi noto'g'ri.")`.

### F15 — LOW — `device_id` pattern'i faqat nuqta/chiziqchadan iborat qiymatga ruxsat beradi

- Dalil: `cloud-api/app/api/devices.py:20` `^[A-Za-z0-9._:-]+$`; desktop `session.py:15` `^[A-Za-z0-9._:-]{8,128}$`; connector `connector.py:72`.
- Ta'sir: `"........"` yoki `"--------"` qabul qilinadi (fayl yo'li emas, shuning uchun past xavf), lekin log/UI'da chalkashtiradi.
- Test: `cloud-api/tests/test_integration_audit.py::test_device_id_rejects_path_like_values` (path-like qiymatlar rad etiladi — PASS).
- Tavsiya: kamida bitta alfanumerik belgi talab qilish.

### F16 — LOW — Development CORS ikkala localhost origin'ga credentials bilan ruxsat beradi

- Dalil: `cloud-api/app/core/config.py:10`, `cloud-api/app/main.py:19-25` (`allow_credentials=True`).
- Ta'sir: mahalliy mashinada `localhost:3000`/`127.0.0.1:3000` da ishlaydigan boshqa sahifa foydalanuvchi sessiyasi bilan API'ga murojaat qilishi mumkin.
- Tavsiya: production'da aniq domenlar; development'da ham bitta origin.

## 3. PASS — tasdiqlangan himoyalar

| # | Himoya | Dalil | Test |
|---|---|---|---|
| P1 | Media upload endpoint'i yo'q | `cloud-api/app/` da `UploadFile`/`multipart`/`File(...)` topilmadi | `test_api_has_no_media_upload_endpoint`, `...::test_api_exposes_no_media_upload_route` |
| P2 | Cookie `HttpOnly`, `SameSite=strict`, `Path=/api/v1`, production'da `Secure` | `auth.py:69-75` | `test_session_cookie_uses_httponly_strict_and_scoped_path`, `...::test_session_cookie_is_httponly_strict_and_scoped` |
| P3 | Sessiya revoke va expiry tekshiriladi | `auth.py:77-94`, `219-228` | `test_session_lookup_checks_revocation_and_expiry`, `...::test_logout_revokes_the_session` |
| P4 | Vazifa so'rovlari `user_id` bilan cheklangan | `tasks.py:158-160, 204-206, 234-236, 260-262, 276-278` | `test_task_endpoints_scope_queries_by_user`, `...::test_other_account_cannot_read_task`, `...::test_other_account_cannot_use_foreign_device` |
| P5 | Qurilma capability allowlist | `devices.py:12-15, 57-58` | `...::test_device_capability_allowlist_is_enforced` |
| P6 | `device_id` desktop va serverda validatsiya qilinadi | `session.py:15`, `connector.py:72, 202-205`, `devices.py:20` | `test_device_and_task_ids_are_validated_before_request`, `...::test_device_id_rejects_path_like_values` |
| P7 | `file_path`/`source_path`/`directory` kabi kalitlar, camelCase va `_path`/`_uri`/`_file` suffikslari bloklanadi (normalizatsiya bilan) | `connector.py:30-86, 283-292`, `tasks.py:16-88` | `test_connector_blocks_snake_case_file_keys`, `test_connector_blocks_camel_case_file_keys`, `test_server_blocks_snake_case_relative_keys`, `test_server_blocks_camel_case_file_keys`, `...::test_task_rejects_snake_case_file_options` |
| P8 | Drive/`/Users`/UNC/`file:`/`./`/`../`/`~/`/fayl kengaytmasi ikkala tomonda bloklanadi; web URL o'tadi | `tasks.py:39-60`, `connector.py:66-74, 297-302` | `test_server_blocks_absolute_paths_in_prompt_text`, `test_connector_blocks_absolute_local_paths`, `test_connector_blocks_unc_share_path`, `test_connector_blocks_file_uri`, `test_server_allows_web_urls_and_plain_text`, `...::test_task_rejects_absolute_path_in_prompt` |
| P9 | Token DPAPI bilan shifrlanadi, notanish format fail-closed | `session.py:120-132` | mavjud `tests/unit/test_cloud_session.py` |
| P10 | Sozlamalar fayli token/parol saqlamaydi | `session.py:143-150` | `test_settings_never_persist_secrets` |
| P11 | Web bearer tokenni browser storage'da saqlamaydi, cookie ishlatadi | `account/page.tsx:23`, `devices/page.tsx:15` | `test_web_api_helper_sends_credentials`, `test_web_does_not_store_auth_token_in_browser_storage` |
| P12 | Web faqat metadata maydonlarini yuboradi | `devices/page.tsx:75-81` | `test_web_never_sends_local_file_metadata`, `test_web_task_payload_uses_only_metadata_fields` |
| P13 | HTTPS loopback'dan tashqarida majburiy; natija hajmi/chuqurligi cheklangan | `connector.py:42-66, 234-265`, `tasks.py:23, 73-83` | `test_config_requires_https_outside_loopback`, `test_connector_rejects_deep_nesting` |

Qo'shimcha: to'liq root test suite **1006 passed, 27 xfailed, 0 failed** (44.77 s), ya'ni yangi testlar mavjud 952+ test bilan birga yashil.

## 4. NOT VERIFIED

| # | Jihat | Sabab | Qanday tekshiriladi |
|---|---|---|---|
| N1 | Cloud API runtime xatti-harakati (FastAPI + SQLAlchemy + argon2) | ~~dependency'lar yo'q~~ **HAL QILINDI**: vaqtinchalik venv yaratildi | Bajarildi: `%TEMP%\opencode\cloud-api-venv` + `pip install -r cloud-api/requirements.txt pytest`; natija 4.1/10-bo'limda — **VERIFIED** |
| N2 | Brauzer cookie/CORS xatti-harakati (F10) | `web/node_modules` yo'q, dev server ishga tushirilmadi | `npm ci` + `npm run dev`, brauzer DevTools → Application → Cookies; login → `/auth/me` |
| N3 | Production muhit xatti-harakati (`Secure` cookie, `DATABASE_URL`, docs o'chirilishi) | xavfsizlik qoidalari bo'yicha production sinov taqiqlangan | alohida staging muhitida `ENVIRONMENT=production` bilan smoke test |
| N4 | Issue #4 ning aniq talab matni | `gh` yo'q, sahifa/API 404 | `gh issue view 4 --repo Ajal9210/studio-AI` bilan solishtirish |

### 4.1 N1 runtime tasdiqi (vaqtinchalik venv)

- Muhit: `%TEMP%\opencode\cloud-api-venv`, Python 3.12.16, fastapi 0.163.1, SQLAlchemy 2.1.8, pydantic 2.14.3, email-validator 2.4.0, httpx 0.28.1, pytest 9.2.0, Authlib 1.9.6, argon2-cffi 25.1.0.
- `pytest tests/test_integration_audit.py -q` → **24 passed, 5 xfailed, 0 failed** (13.59 s).
- `pytest tests -q` (to'liq cloud-api suite) → **52 passed, 5 xfailed, 0 failed** (19.80 s) — F1-F3 metadata o'zgarishi mavjud runtime testlarni buzmadi.
- Ikki test-moslik nuqsoni faqat test tomonida tuzatildi (mahsulot kodi o'zgarmadi):
  1. `email-validator` 2.4.0 `.test`/`.local`/`.invalid` domenlarini rad etadi → sintetik email'lar `@example.com` ga o'tkazildi (`cloud-api/tests/test_integration_audit.py`).
  2. Yangi FastAPI'da `app.routes` router wrapper'larini ham qaytaradi (`_IncludedRouter.path` yo'q) → yo'llar `app.openapi()["paths"]` orqali olinadi.
- Qolgan 5 xfail — aynan ochiq nuqsonlar: F4 (rate limit), F5 (cancel terminal 409), F6 (GET license yozuvi), F7 (email tasdiqlash), F8 (staging dev token). Ular tuzatilganda XPASS bo'ladi.

## 5. Regression testlar xaritasi

Yangi fayllar (faqat qo'shilgan, hech qanday mavjud fayl o'zgartirilmagan):

1. `tests/unit/test_cloud_integration_audit.py` — **89 test** (80 PASS, 9 strict xfail). F1-F3 tuzatilgach 17 xfail oddiy testga aylandi va 14 yangi himoya testi qo'shildi; F4 tuzatilganda 1 xfail 2 real testga almashtirildi. Hozir ishlaydi:
   - desktop connector/session xatti-harakati (mock'siz, sintetik qiymatlar),
   - Cloud API `_validate_metadata` AST orqali import'siz qayta qurilib tekshiriladi,
   - web va API statik kontraktlari,
   - har bir **ochiq** nuqson uchun aynan bitta xfail (tuzatilganda XPASS bo'lib signal beradi).

2. `cloud-api/tests/test_integration_audit.py` — **31 test** (unittest + TestClient + temp SQLite; runtime'da **27 passed, 4 xfailed**):
   - hisoblar/qurilmalar izolyatsiyasi, sessiya cookie bayroqlari, logout revoke, desktop bearer,
   - metadata filtri (snake_case, camelCase, relative, `file:` URI, fayl nomi — barchasi PASS),
   - vazifa holati mashinasi (claim → running, cancel → cancel_requested, complete acknowledge),
   - GET `/licenses/me` yozuvining runtime isboti (subscription'siz sintetik hisob),
   - rate limit: 5 xato urinishdan keyin 429 + `Retry-After`, muvaffaqiyat hisoblagichni tozalaydi, boshqa hisob bloklanmaydi,
   - `expectedFailure` bilan belgilangan **4** nuqson (F1-F4 tuzatilgach 3+1 tadan olib tashlandi).

3. `docs/cloud-integration-audit-issue-4.md` — shu hisobot.

Strict xfail siyosati: nuqson tuzatilsa test XPASS bo'ladi va suite yiqiladi — bu ataylab shunday, chunki xfail'ni o'sha commitda olib tashlash kerak.

## 6. Buyruqlar (dalil)

```powershell
# 1. Yangi regressiya testlari (ishlaydi)
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:COVERAGE_FILE = "$env:TEMP\audit.coverage"
.\.venv\Scripts\python.exe -m pytest tests/unit/test_cloud_integration_audit.py -p no:cacheprovider -q

# 2. To'liq root suite (regressiya yo'q)
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -q --basetemp="$env:TEMP\audit-basetemp"

# 3. Lint
.\.venv\Scripts\ruff.exe check tests/unit/test_cloud_integration_audit.py cloud-api/tests/test_integration_audit.py
.\.venv\Scripts\ruff.exe format --check tests/unit/test_cloud_integration_audit.py cloud-api/tests/test_integration_audit.py

# 4. Cloud API runtime testlari (vaqtinchalik venv, cloud-api ichida)
$venv = Join-Path $env:TEMP "opencode\cloud-api-venv"
& "$venv\Scripts\python.exe" -m pip install -q -r requirements.txt pytest
& "$venv\Scripts\python.exe" -m pytest tests/test_integration_audit.py -q -p no:cacheprovider
& "$venv\Scripts\python.exe" -m pytest tests -q -p no:cacheprovider
```

Natijalar (F1-F3 tuzatishidan keyin):

| Buyruq | Natija |
|---|---|
| `pytest tests/unit/test_cloud_integration_audit.py` | **PASS** — 80 passed, 9 xfailed, 0 failed (0.84 s) |
| `pytest` (to'liq root suite) | **PASS** — 1039 passed, 9 xfailed, 0 failed (32.84 s); birinchi yurgizishda `test_gui_window.py` da Qt teardown error bir marta chiqdi, alohida va qayta yurgizishda PASS (cloud o'zgarishlariga aloqasi yo'q) |
| `ruff check` (yangi `ratelimit.py` + root audit testi) | **PASS** — "All checks passed" |
| `ruff check` (cloud-api fayllari) | **PASS (yangi xato yo'q)** — faqat oldindan mavjud B008/I001/UP017/RUF001/E501 qoldi (baseline backup'da ham bir xil) |
| `ruff format --check` (`ratelimit.py`, root audit testi) | **PASS** |
| `py_compile` (8 py fayl) | **PASS** |
| `pytest cloud-api/tests/test_integration_audit.py` (vaqtinchalik venv) | **PASS** — 27 passed, 4 xfailed, 0 failed (15.68 s) |
| `pytest tests` (to'liq cloud-api suite, vaqtinchalik venv) | **PASS** — 55 passed, 4 xfailed, 0 failed (22.05 s) |

## 7. Tavsiya etilgan tuzatish tartibi

1. ~~**F1 + F2 + F3**~~ — **bajarildi (9-bo'lim)**: camelCase normalizatsiya, suffiks bloklash, `search` asosidagi yo'l patterni (`file:`, UNC, `~`, `./`, `../`, fayl kengaytmalari) ikkala tomonda bir xil.
2. ~~**F4**~~ — **bajarildi (11-bo'lim)**: login/desktop-login uchun 5 xato/15 daqiqa, qurilma ro'yxati 60/min, heartbeat 240/min, vazifa yaratish 60/min; 429 + `Retry-After`.
3. **F7 + F8** — email tasdiqlash siyosati va dev token sharti.
4. **F5 + F6** — cancel semantikasi (409) va GET yozuvini olib tashlash + `Subscription` unikalligi.
5. **F9 + F13 + F14** — startup konfiguratsiya tekshiruvlari va xato tiplarini birxillashtirish.
6. **F10** — same-origin proxy yoki cookie siyosatini qayta ko'rib chiqish (brauzerda tasdiqlash bilan).
7. **F11 + F12 + F15 + F16** — qurilma revoke, sessiyani qurilmaga bog'lash, pattern va CORS gigienasi.

Har bir tuzatishdan keyin mos strict xfail testini oddiy testga aylantirish va `docs/cloud-connector-api-contract.md` ni yangilash kerak.

## 8. Qolgan xavflar

- Cloud API runtime xatti-harakati **vaqtinchalik venv'da tekshirildi** (N1 VERIFIED), lekin bu venv pinned bo'lmagan yangi paket versiyalarini oldi (fastapi 0.163.1, SQLAlchemy 2.1.8, pytest 9.2.0). Production/staging'da `requirements.txt` range'lari boshqa versiyalarni berishi mumkin — CI'da pinned lock tavsiya etiladi.
- Brauzer cookie/CORS muammosi (F10) faqat kod daliliga asoslangan; foydalanuvchi oqimida bu "login ishlamaydi" ko'rinishida chiqishi mumkin.
- Audit Issue #4 ning **aniq matni** bilan solishtirilmagan (N4); talablar boshqacha bo'lsa, doira kengaytirilishi kerak.
- `web` build/lint tekshirilmadi (`node_modules` yo'q) — statik matn tekshiruvi TypeScript xatolarini ushlamaydi.
- Rate limiter **jarayon ichida** (in-process) ishlaydi: bir nechta worker/replica bo'lsa, har biri o'z budjetini sanaydi. Production'da umumiy store (Redis) yoki gateway darajasidagi limit kerak — bu F4 tuzatishining ochiq cheklovi.
- Bu hisobot "cloud 100% xavfsiz" degani emas: **12 nuqson ochiq (0 HIGH), F1-F4 tuzatildi**. Runtime suite yashil, ammo 4 xfail aynan shu ochiq nuqsonlarni ko'rsatib turadi.

## 9. F1-F3 tuzatish jurnali

- Branch: `work/opencode-fix-metadata` (asos: audit commit `575d1cd`).
- Yondashuv: alohida umumiy paket yaratish o'rniga **bir xil qoidalar ikkala deployable'da** (desktop `connector.py` + cloud API `tasks.py`) saqlandi; sabab — cloud-api alohida xizmat, desktop esa o'z himoyasini mustaqil saqlashi kerak. Qoidalar `docs/cloud-connector-api-contract.md` "Metadata rules" bo'limida rasmiylashtirilgan.
- O'zgargan fayllar:
  1. `src/wedding_editor/cloud/connector.py` — `FORBIDDEN_METADATA_KEYS`, `SENSITIVE_KEY_SUFFIXES`, `LOCAL_PATH_PATTERN`, `_normalize_metadata_key`, `_is_forbidden_metadata_key`; `_metadata_only` endi `search` va normalizatsiya ishlatadi.
  2. `cloud-api/app/api/tasks.py` — xuddi shu qoidalar (`FORBIDDEN_OPTION_KEYS` kengaytirildi, `SENSITIVE_KEY_SUFFIXES`, `LOCAL_PATH`, normalizatsiya helperlari).
  3. `tests/unit/test_cloud_integration_audit.py` — 17 strict xfail oddiy testga aylandi, 14 yangi test (web URL/oddiy matn o'tadi, `file_size` kabi xavfsiz kalitlar o'tadi).
  4. `cloud-api/tests/test_integration_audit.py` — 3 `expectedFailure` olib tashlandi.
  5. `docs/cloud-connector-api-contract.md` — "Metadata rules" bo'limi.
  6. shu hisobot.
- Yangi xatti-harakat (sintetik dalil):
  - bloklanadi: `filePath`, `sourcePath`, `Path`, `FILE_PATH`, `image_path`, `\\\\server\\share\\clip.mp4`, `file:///C:/Media/clip.mp4`, `./relative/clip.mp4`, `../clips/a.mp4`, `~/Videos/a.mp4`, `IMG_0042.mov`, `video.MP4`;
  - o'tadi: `https://cloud.example.com/api/v1`, `http://127.0.0.1:8000/account`, `profile: wedding`, `file_size`, `source_media_policy`.
- Cheklovlar: fayl nomi endi **barcha** matn maydonlarida (prompt, error, result) bloklanadi — bu contract talabiga mos, lekin foydalanuvchi promptida fayl nomi uchrasa 422 qaytadi. Kengaytma ro'yxati (`mp4`, `mov`, `mxf`, `wav`, `prproj`, `aep`, `jpg`, ...) kodda yagona ro'yxat sifatida ikkala faylda takrorlanadi — yangi format qo'shilsa ikkalasini ham yangilash shart.
- Tekshirilmagan: cloud API runtime **keyinchalik tekshirildi** — 10-bo'limga qarang (24 passed, 5 xfailed; 52 passed, 5 xfailed). F4 tuzatilgach 27/4 va 55/4 bo'ldi (11-bo'lim).

## 10. Runtime tasdiq jurnali (N1 yopilishi)

- Sana: 2026-11-15. Branch: `work/opencode-fix-metadata` (asos `d9a8949`).
- Foydalanuvchi ruxsati bilan **vaqtinchalik** venv yaratildi; loyihaning `.venv`iga hech qanday paket o'rnatilmadi: `%TEMP%\opencode\cloud-api-venv`.
- O'rnatilgan: `cloud-api/requirements.txt` + `pytest` (Python 3.12.16).
- Natijalar:
  | Suite | Natija |
  |---|---|
  | `tests/test_integration_audit.py` | **24 passed, 5 xfailed, 0 failed** (13.59 s) |
  | `tests` (to'liq cloud-api) | **52 passed, 5 xfailed, 0 failed** (19.80 s) |
- `test_integration_audit.py` da faqat test tomonidagi 2 moslik tuzatildi (mahsulot kodi tegilmadi):
  1. sintetik email domeni `example.test` → `example.com` (email-validator 2.4.0 reserved domenlarni rad etadi);
  2. media-upload route tekshiruvi `app.routes` → `app.openapi()["paths"]` (yangi FastAPI wrapper'lari `.path` bermaydi).
- Backup: `backups/fix-metadata-20261115/cloud-api__tests__test_integration_audit.before-runtime-run.py` (SHA-256 `77FE8B52…`, manba bilan mos).
- Xulosa: **F1-F3 statik + runtime dalil bilan PASS**; 5 xfail ochiq F4-F8 nuqsonlarini bildiradi va tuzatilganda XPASS signali beradi.

## 11. F4 tuzatish jurnali (rate limiting)

- Branch: `work/opencode-fix-metadata` (asos `629aaed`).
- Yondashuv: yangi dependency qo'shilmadi. `cloud-api/app/core/ratelimit.py` — thread-safe sliding-window store, `math.ceil` bilan `Retry-After` (sekund), identifikatorlar SHA-256 qisqartmasi bilan kalitga aylanadi (xom email saqlanmaydi). `RATE_LIMIT_ENABLED` (default `true`) orqali o'chirish mumkin.
- Limitlar:
  | Scope | Limit | Kalit |
  |---|---|---|
  | `auth.login` | 5 xato / 15 daqiqa | client IP + email |
  | `auth.desktop_login` | 5 xato / 15 daqiqa | client IP + email |
  | `devices.register` | 60 / daqiqa | client IP |
  | `devices.heartbeat` | 240 / daqiqa | client IP |
  | `tasks.create` | 60 / daqiqa | client IP |
- Xatti-harakat: login'da `check` parol tekshiruvidan **oldin** ishlaydi (argon2 CPU sarfi cheklanadi), xato urinishdan keyin `record`, muvaffaqiyatli kirishda `clear` — ya'ni to'g'ri parol kiritgan foydalanuvchi blokdan chiqadi. Limitdan oshgan so'rov `429` + `Retry-After` oladi; CORS `expose_headers=["Retry-After"]` qo'shildi.
- O'zgargan fayllar:
  1. `cloud-api/app/core/ratelimit.py` (yangi) — store, `Limit`, limitlar, `limiter()` dependency.
  2. `cloud-api/app/core/config.py` — `rate_limit_enabled: bool = True`.
  3. `cloud-api/app/api/auth.py` — `login` va `desktop_login` da check/record/clear.
  4. `cloud-api/app/api/devices.py` — register/heartbeat route'larida limiter dependency.
  5. `cloud-api/app/api/tasks.py` — task creation route'ida limiter dependency.
  6. `cloud-api/app/main.py` — `Retry-After` sarlavhasini CORS orqali ochish.
  7. `tests/unit/test_cloud_integration_audit.py` — xfail o'rniga 2 real statik test.
  8. `cloud-api/tests/test_integration_audit.py` — `expectedFailure` olib tashlandi, 2 yangi runtime test, `setUp`/`tearDown` da limiter reset.
  9. `docs/cloud-connector-api-contract.md` — aniq limitlar va 429 semantikasi.
  10. shu hisobot.
- Dalil (runtime): 12 xato urinish → `[401] * 5 + [429]`, `Retry-After >= 1`; muvaffaqiyatli login hisoblagichni tozalaydi; bir hisobning xatolari boshqa hisob login'iga ta'sir qilmaydi.
- Backup: `backups/fix-ratelimit-20261115/` — 9 fayl (8 o'zgartirilgan + `main.py`), har biri SHA-256 bilan tasdiqlangan.
- Ochiq cheklov: limiter in-process; ko'p worker'li deploy'da umumiy store kerak. Shu sabab F4 faqat **bitta jarayon** doirasida to'liq kafolat beradi.
