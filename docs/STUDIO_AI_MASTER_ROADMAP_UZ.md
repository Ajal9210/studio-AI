# Studio AI — Yagona asosiy mahsulot rejasi (yangilangan)

**Holat:** asosiy loyiha rejasi  
**Sana:** 2026-11-25  
**Ishchi integratsiya branchi:** `work/real-workstation-validation`  
**Maqsad:** mavjud kod va imkoniyatlarni bir mahsulotga jamlab, foydalanuvchi kompyuterida Adobe Premiere Pro bilan amalda ishlaydigan, o‘rnatiladigan Studio AI mahsulotini yetkazish.

> Ushbu hujjat Studio AI uchun yagona ustuvor yo‘l xaritasidir. Oldingi rejalar, auditlar va texnik kontraktlar tarixiy dalil yoki quyi darajadagi spetsifikatsiya sifatida saqlanadi. Ular ushbu hujjatga zid bo‘lsa, ushbu rejaning mahsulot arxitekturasi ustun turadi.

## 1. Mahsulotning qat’iy arxitektura qarori

**Studio AI mustaqil video muharrir emas. Asosiy ish muhiti Adobe Premiere Pro. Montaj ham, foydalanuvchining yakuniy ko‘rigi ham, yakuniy render/eksport ham Premiere Pro ichida bajariladi.**

Studio AI Premiere Pro loyihasida mavjud bo‘lgan video va audio materiallarni, binlarni, kliplarni va mavjud kontekstni integratsiya orqali tahlil qiladi. Foydalanuvchidan videolarni Studio AI Web/Desktop serveriga alohida yuklash yoki video fayl manzillarini Studio AI ga kiritish talab qilinmaydi. Tahlil Premiere ichidagi materiallarga Premiere integratsiyasi orqali kirish asosida bajariladi.

AI tahlil natijasida Premiere Pro ichida **yangi, alohida Timeline/Sequence** yaratadi va taklif qilingan montajni shu yerga joylashtiradi. Asl media va asl sequence xavfsiz saqlanadi. Foydalanuvchi yangi sequence'ni ko‘rib chiqadi, o‘zgartiradi va tayyor deb topgach renderni o‘zi Premiere Pro orqali boshlaydi.

### 1.1 Komponentlarning vazifasi

| Komponent | Asosiy vazifasi | Bajarmaydigan ish |
|---|---|---|
| Premiere Pro + Studio AI CEP/UXP/Bridge integratsiyasi | Materiallarni ko‘rish/tahlil qilish, AI montaj rejasini sequence'ga aylantirish, foydalanuvchi ko‘rigi va tahriri, yakuniy render/eksport | Renderni Studio AI cloud serveriga topshirish |
| Studio AI Desktop | Premiere bilan avtomatik va xavfsiz aloqa; integratsiya agenti; foydalanuvchi tahrirlarini va AI natijalarini qayd etish; loyiha holati; litsenziya, foydalanish vaqti va hisob-kitob | Mustaqil video muharrir, alohida timeline yoki render engine bo‘lish |
| Studio AI Cloud/API | Hisoblar, litsenziyalar, qurilmalar, obuna/to‘lov, foydalanish hisoboti, AI xizmatlari va admin boshqaruvi | Foydalanuvchining video fayllarini majburiy qabul qilish yoki Premiere renderini bajarish |
| Studio AI Web | Ro‘yxatdan o‘tish, hisob/litsenziya, qurilmalar, obuna, yordam, Desktop yuklab olish va admin portali | Asosiy montaj muhiti bo‘lish |

### 1.2 Asosiy ish oqimi

1. Foydalanuvchi Adobe Premiere Pro'da o‘z loyihasini ochadi va media materiallarini odatdagidek Premiere'ga joylaydi.
2. Studio AI paneli faol Premiere loyiha/sequence va ruxsat etilgan media metadata/kontekstini tekshiradi.
3. Foydalanuvchi tahlil turini va montaj profilini tanlaydi. Wedding/ceremony kabi profillar qo‘llab-quvvatlanadi.
4. AI sahna, kadr, nutq, audio, sinxronizatsiya, takroriy kadr, sifat va hikoya tuzilishini tahlil qiladi. Og‘ir hisoblash zarur bo‘lsa, xavfsiz metadata yoki zarur bo‘lgan cheklangan tahlil ma’lumotlari cloud AI xizmatiga yuborilishi mumkin, ammo media fayllarni to‘liq yuklash default talab bo‘lmaydi.
5. AI montaj qarorlari va QC natijasini tuzadi.
6. Integratsiya Premiere Pro ichida yangi sequence yaratadi va montajni native Premiere obyektlari sifatida joylashtiradi. Asl sequence o‘zgartirilmaydi.
7. Foydalanuvchi natijani ko‘radi, o‘zgartiradi, kerakli qismlarni almashtiradi va tasdiqlaydi.
8. Studio AI foydalanuvchi kiritgan tahrirlarni AI yaratgan boshlang‘ich holatdan ajratib qayd etadi va qayta ochish/tiklash imkonini beradi.
9. Foydalanuvchi yakuniy render/eksportni Premiere Pro ichida o‘zi ishga tushiradi. Studio AI renderni avtomatik boshlamaydi.

## 2. Mahsulot talablarining o‘zgarmas qoidalari

- **Premiere-first:** birinchi to‘liq va qo‘llab-quvvatlanadigan integratsiya Adobe Premiere Pro.
- **Native timeline:** natija Premiere ichida tahrirlanadigan native sequence/clip/effect/marker obyektlari bo‘lishi kerak; faqat EDL/XML fayl chiqarish yetarli emas.
- **User-in-control:** AI hech qachon foydalanuvchining roziligisiz asl sequence'ni almashtirmaydi yoki yakuniy renderni boshlamaydi.
- **Original-safe:** asl media, loyiha va sequence saqlanadi; AI natijasi yangi sequence yoki aniq nomlangan nusxada yaratiladi.
- **No mandatory media upload:** video manzillarini kiritish yoki barcha videolarni Studio AI serveriga yuklash talab qilinmaydi. Mahalliy Premiere konteksti asosiy manba.
- **Edit preservation:** foydalanuvchi o‘zgartirgan qismlar aniqlanadi, saqlanadi, versiyalanadi va AI qayta ishlaganda tasodifan ustidan yozilmaydi.
- **Desktop is companion:** Desktop faqat aloqa, nazorat, saqlash, litsenziya va hisob-kitob qatlamidir.
- **Render belongs to Premiere:** render/eksportni foydalanuvchi Premiere Pro orqali bajaradi. Studio AI render engine yaratmaydi.
- **Offline tolerance:** internet uzilsa, mahalliy Premiere loyihasi va foydalanuvchi tahrirlari saqlanishi; cloud talab qilmaydigan ishlar davom etishi kerak. Litsenziyaning offline grace qoidasi alohida boshqariladi.
- **One product, no beta sprawl:** parallel beta mahsulotlar va yangi keraksiz branchlar yaratilmaydi. Mavjud tarixiy branchlar o‘chirilmaydi, integratsiya bitta belgilangan branchda yuritiladi.
- **Evidence before done:** kod, test va haqiqiy ish natijasi bilan tasdiqlanmagan vazifa bajarildi deb belgilanmaydi.

## 3. Ish bosqichlari

Har bir bosqich yakunida kod o‘zgarishlari, testlar, dalillar, qolgan muammolar va keyingi bosqichga tayyorlik bo‘yicha yagona hisobot beriladi. Bloklovchi xato bo‘lsa keyingi bosqichga o‘tilmaydi.

### 0-bosqich. Arxitekturani va mavjud mahsulotni yakuniy inventarizatsiya qilish
- Mavjud branchlarni, PR'larni, Desktop, CEP/Bridge, Cloud API, Web, AI Core va testlarni to‘liq xaritalash.
- Takroriy va eskirgan funksiyalarni aniqlash; foydali kodni yo‘qotmasdan yagona integratsiya branchiga yig‘ish.
- Hozir ishlaydigan, qisman ishlaydigan, maket/stub va tekshirilmagan imkoniyatlarni alohida belgilash.
- Oldingi auditlar va `docs/ai-core-roadmap-v1.md`, Premiere kontraktlari, test rejalari bilan moslikni tekshirish.
- Natija: tasdiqlangan baseline, komponentlar xaritasi, qarama-qarshi talablar ro‘yxati.

### 1-bosqich. Premiere integratsiyasining ishonchli poydevori
- CEP/Bridge panelini qo‘llab-quvvatlanadigan Premiere versiyalarida ishga tushirish.
- Desktop Bridge bilan avtomatik pairing, qayta ulanish, health-check va xavfsiz autentifikatsiya.
- Faol Premiere project, sequence, bin va clip kontekstini o‘qish uchun ruxsatlar va API imkoniyatlarini aniqlash.
- Bridge buyruqlari uchun versiyalangan, validatsiyalangan protokol; timeout, retry, idempotency va xatolarni qayta tiklash.
- Pairing tokenlarini xavfsiz saqlash; localStorage'dagi credential xavfini bartaraf etish.
- Natija: Desktop va Premiere o‘rtasida uzluksiz, autentifikatsiyalangan aloqa.

### 2-bosqich. Premiere ichidagi media tahlili va AI Core
- Media fayllarni serverga majburiy ko‘chirmasdan Premiere kontekstidan tahlil qilish.
- Klip metadata, duration, frame rate, audio kanallar, timecode, sequence parametrlarini olish.
- Scene/shot detection, kadr sifati, blur, exposure, duplicate, face/presence kabi kerakli tahlillar.
- Nutq/transkripsiya, audio event, musiqa/nutq muvozanati va audio sifatini baholash.
- Multi-camera/audio sync, continuity, gap/overlap va texnik muammolarni aniqlash.
- Story intelligence: voqealar ketma-ketligi, muhim lahzalar, hikoya ritmi va montaj tavsiyalari.
- Wedding/ceremony kabi montaj profillari, manual-review talab qiladigan noaniq sahnalarni ajratish.
- Maxfiylik: cloud AI kerak bo‘lganda faqat zarur metadata yoki foydalanuvchi roziligi bilan cheklangan tahlil ma’lumotlari; media upload default emas.
- Natija: tekshiriladigan tahlil modeli, ishonch ko‘rsatkichlari va izohlangan montaj qarorlari.

### 3-bosqich. AI montajni Premiere Timeline'ga chiqarish
- Montaj qarorlarini aniq timeline modeliga aylantirish: source in/out, track, timebase, transition, audio, marker va sequence setting.
- Premiere ichida yangi sequence yaratish; original sequence'ni himoyalash.
- Clip mapping va source media referenslarini Premiere project item'lariga bog‘lash.
- Transition/effect/audio qo‘llashda Premiere versiyasi va mavjud plugin imkoniyatlarini tekshirish.
- Importdan keyingi validation: offline media, missing clip, noto‘g‘ri timecode, track collision, duration mismatch.
- Wedding profile uchun scene review plan va manual-review markerlarini joylashtirish.
- Natija: Premiere ichida to‘liq tahrirlanadigan AI draft timeline.

### 4-bosqich. Foydalanuvchi tahrirlarini himoyalash va qayta ishlash
- AI yaratgan boshlang‘ich sequence snapshot'i va foydalanuvchi o‘zgarishlarini farqlash.
- Foydalanuvchi o‘zgartirgan clip, trim, track, transition, effect, audio va markerlarni qayd etish.
- Autosave/snapshot, versiyalar tarixi, restore va loyiha qayta ochilganda tiklash.
- AI qayta tahlil yoki regenerate paytida user-edited segmentlarni himoyalash; overwrite faqat aniq tasdiq bilan.
- Conflict resolution: AI tavsiyasi va foydalanuvchi tahriri to‘qnashsa, foydalanuvchi tahriri ustun.
- Natija: foydalanuvchi mehnati yo‘qolmaydigan va nazorat qilinadigan workflow.

### 5-bosqich. AI Quality Inspector
- Structural QC: timeline bo‘shliqlari, overlap, black frame, offline media, track va sequence xatolari.
- Media QC: fokus/blur, exposure, rang, kadr barqarorligi va texnik nuqsonlar.
- Sync QC: audio-video sync, multicam sync, drift va gaplar.
- Audio QC: clipping, peak/loudness, shovqin, silence va dialog tushunarliligi.
- Render-readiness QC: missing media, unsupported effect/plugin, sequence setting va eksportga tayyorgarlik.
- Policy/creative QC: takroriy kadrlar, continuity, noaniq sahnalar, manual-review ogohlantirishlari.
- QC report: muammo, vaqt kodi, og‘irlik, ishonch, sabab va tavsiya.
- Repair actions: xavfsiz tuzatishlar uchun foydalanuvchi tasdig‘i bilan Premiere timeline'ga qo‘llash; asl holatni saqlash.
- Natija: foydalanuvchi renderdan oldin tekshirishi mumkin bo‘lgan to‘liq QC hisoboti.

### 6-bosqich. Desktop yordamchi ilovasini mahsulot darajasiga yetkazish
- Professional, ishlaydigan Windows UI; maket yoki soxta tugmalar emas.
- Premiere connection status, active project/sequence, AI job status, sync va xatolar.
- AI draft, tahlil hisoboti, user edit snapshot va versiyalarni boshqarish.
- Litsenziya holati, amal qilish muddati, qolgan foydalanish vaqti/limit, qurilmalar.
- Foydalanish hisob-kitobi: AI tahlil sarfi, vaqt, tarif va billing yozuvlari; aniq va audit qilinadigan hisob.
- Offline holat, qayta ulanish, lokal cache va tiklash.
- Loglar va diagnostika; foydalanuvchi shaxsiy media yo‘llarini keraksiz cloud loglariga yozmaslik.
- Windows installer, versiya, imzolash imkoniyati, yangilash va toza uninstall.
- Desktop mustaqil timeline, media editor yoki render paneliga aylanmaydi.

### 7-bosqich. Hisob, litsenziya, billing va xavfsizlik
- Ro‘yxatdan o‘tish/kirish, parolni tiklash va email tasdiqlash.
- Signed license validation, feature entitlements, expiry, grace period va offline policy.
- Device activation/deactivation, limitlar va qurilma heartbeat.
- Tarif/obuna/to‘lov provayderi bilan haqiqiy integratsiya; faqat UI yoki mock payment emas.
- AI foydalanish metering, quota, invoice va billing reconciliation.
- API authorization, account isolation, rate limiting, audit log, secret management.
- DB migratsiyalari, backup/restore, PostgreSQL tekshiruvi.
- Natija: ishonchli va tekshiriladigan account/licensing/billing tizimi.

### 8-bosqich. Web va Admin portali
- Web: account, subscription, devices, billing, help/support va Desktop installer download.
- `/studio` sahifasidagi Desktop yuklab olish tugmasi haqiqiy, joriy Windows installeriga olib borishi; versiya va checksum ko‘rsatilishi.
- Web montaj muhiti emas; Premiere-first mahsulotni boshqarish va yuklab olish portali.
- Admin: users, licenses, subscriptions, devices, AI jobs, usage/cost, queues, support, logs, health, permissions va audit.
- Barcha tugmalar haqiqiy API amallariga ulangan; placeholder panel yoki soxta statistikalar yo‘q.
- UZ/RU/EN to‘liq lokalizatsiya va responsive UI.

### 9-bosqich. Barqarorlik, kuzatuv va xavfsiz ishlash
- Bridge reconnect, Desktop crash recovery va Premiere restart recovery.
- AI job queue, progress, cancel/retry, idempotency va natija persistence.
- Cloud API va worker monitoring; cloud worker faqat cloud vazifalariga, hech qachon Premiere renderiga emas.
- Rate limit, timeout, retry/backoff, dead-letter va observability.
- Katta loyihalar, uzun sequence, ko‘p track, turli frame rate va katta media kutubxonalar.
- Maxfiylik, token himoyasi, local file path leakage va metadata sanitization.
- Internet uzilishi va API unavailable holatlarida xavfsiz degrade.

### 10-bosqich. To‘liq test va foydalanuvchi kompyuterida real sinovga tayyorlash
- Unit/integration/API/DB/security testlarini to‘liq ishga tushirish.
- Premiere Bridge va CEP E2E: connect, inspect, analyze, create sequence, modify, save, reopen.
- Real Premiere Pro bilan haqiqiy video/audio materiallarda test; synthetic testlar real test o‘rnini bosmaydi.
- AI natijasini qo‘lda ko‘rib chiqish: timeline accuracy, clip mapping, sync, transitions, audio.
- User edit preservation va AI regenerate conflict testlari.
- QC report va repair action testlari.
- Yakuniy render foydalanuvchi Premiere'da boshlanishi va natija Premiere eksporti bo‘lishi tekshiriladi.
- Desktop installer clean install/uninstall/update va turli Windows muhitlari.
- UZ/RU/EN, account/license/device/billing, offline, reconnect va katta loyiha testlari.
- Natija: dalillar bilan test report, bloklovchi xatolarsiz real user test paketi.

### 11-bosqich. Foydalanuvchiga topshirish va yakuniy release
- Bitta versiyalangan Windows installer va rasmiy yuklab olish manzili.
- Foydalanuvchi uchun qisqa o‘rnatish, Premiere ulash, birinchi tahlil va AI timeline qo‘llanmasi.
- Ma’lum cheklovlar va mos Premiere versiyalari ro‘yxati.
- Test hisobotlari, checksum, release notes va support yo‘li.
- Web/API release va DB migration faqat alohida ruxsat hamda backup/recovery rejasi bilan.
- Foydalanuvchi o‘z kompyuterida real sinovdan o‘tkazadi; uning natijalariga qarab keyingi tuzatishlar bajariladi.
- Natija: bitta ishlaydigan mahsulot, parallel beta nusxalar emas.

### 12-bosqich. Keyingi montaj dasturlariga kengayish
- Premiere integratsiyasi barqaror release bo‘lgandan keyin umumiy Editing Host Adapter API.
- Keyingi dasturlar uchun alohida connector/adapter va mos native timeline writer.
- Har bir yangi dastur uchun mustaqil compatibility va E2E test.
- Premiere asosiy va birinchi qo‘llab-quvvatlanadigan platforma bo‘lib qoladi; yangi integratsiyalar Premiere workflow'ni buzmaydi.

## 4. Hozirgi holat va bajarilgan ishlarni hisobga olish

Quyidagilar oldingi branch audit va joriy integratsiya ishlarida mavjud deb qayd etilgan, ammo bu ularning hammasi yakuniy mahsulotda to‘liq ishlashini anglatmaydi:

- Mavjud CEP paneli va Bridge kodi bor; haqiqiy Premiere E2E hali talab qilinadi.
- EDL/XML/QC/manifest yaratish kodlari bor; ular Premiere'da to‘liq native, tekshirilgan montajga aylanishi isbotlanishi kerak.
- Wedding profile uchun 20 sahnali review plan va regression testi integratsiya qilingan.
- Cloud metadata privacy validatorlari va DB-backed rate limitlar kuchaytirilgan.
- PostgreSQL migration verifier 0007 desktop error reports migration va tegishli ustun/index tekshiruvlari bilan yangilangan; disposable PostgreSQL'da bajarilgan test dalili hali yo‘q.
- Desktop UI'da Overview, Diagnostics, Integrations va Settings boshqaruvlari qo‘shilgan; to‘liq Premiere-first workflow bilan E2E tekshirilishi kerak.
- Installer config va FFmpeg versiya pin mavjud; muvaffaqiyatli build, clean install va real Premiere bilan ishlashi hali dalillanishi kerak.
- Cloud API licensing endpointlari bor; to‘liq purchase/payment activation va billing reconciliation yakunlangan deb hisoblanmaydi.
- Premiere Bridge credential saqlashida localStorage xavfi aniqlangan; xavfsiz saqlash va migration talab qilinadi.
- Premiere Timeline versiyalari uchun lokal SQLite tarix, project+sequence bo‘yicha ajratilgan ro‘yxat, SHA-256 yaxlitlik tekshiruvi va Desktop'da tarixni ko‘rish oynasi qo‘shildi. Eski snapshotni Premiere'ga tiklash hali mavjud emas; bu band qisman.
- Premiere ingest endi faol Sequence'dagi fayllarni bir nechta xavfsiz SOURCE ildizidan indekslashga tayyor: har bir media yozuvi aniq `source_path` bilan bog‘langan, ildizlar OUTPUT/TOOLS bilan kesishmasligi tekshiriladi, scene/audio-sync oqimlari shu yozuvni ishlatadi. Sintetik multi-root testi qo‘shildi; test runner ishga tushmagani va haqiqiy Premiere sinovi yo‘qligi sababli real ishlashi tasdiqlanmagan.
- AI Timeline XML importi ham endi barcha Premiere SOURCE ildizlarini Desktop worker natijasidan Bridge'ga uzatadi; bitta ildiz bilan cheklanib qolmaydi. Import buyrug‘i Desktop litsenziya/tasdiqidan keyin CEP panelida yakuniy tasdiq bilan bajariladi.
- Timeline tarixidan snapshotni FCP7 XML orqali yangi Sequence sifatida tiklash serializeri, Desktop tasdiqlash oynasi va Bridge multi-root SOURCE tekshiruvi qo‘shildi. Import Desktop litsenziya tekshiruvi va foydalanuvchi tasdig‘idan keyin navbatga tushadi; CEP panelida alohida yakuniy tasdiq saqlanadi. Serializer arxivdagi klip vaqtlarini sequence FPS asosida tiklaydi; turli source FPS, speed change, transition/effect/keyframe va ayrim Premiere metadata'lari snapshotda yo‘qligi sababli bunday holatlar xavfsiz tiklashda rad etiladi yoki to‘liq native restore deb hisoblanmaydi. Haqiqiy Premiere import/E2E tekshiruvi shart.
- Import navbati command yaratilayotgan paytda to‘liq authorization receipt va XML SHA-256 bilan atomik yoziladi. CEP yakuniy tasdiqdan so‘ng `/authorize` orqali XML o‘zgarmaganini qayta tekshiradi; hash mos kelmasa Premiere host chaqirilmaydi.
- CI holati: PR bilan bog‘langan oxirgi ko‘rinadigan GitHub Actions joblari `failure` bilan tugagan, lekin joblarda bajarilgan step va log yo‘q; qayta ishga tushirish ham runner step'lariga yetmagan. Eng yangi commit uchun workflow natijasi hozircha yo‘q. Shu sababli Python/CEP testlari PASS deb belgilanmaydi.
- Hozirgi ma’lumotlarga ko‘ra, deployed Render branch va integratsiya branchi bir xil emas. Hech qanday deploy yoki production o‘zgarishi ushbu reja bilan avtomatik ruxsat etilmaydi.

Har bir bandning statusi quyidagi qiymatlardan biri bilan yuritiladi: **Bajarildi (dalil bor)**, **Qisman**, **Bajarilmadi**, **Tekshirilmagan**, **Bloklangan**. Faqat test dalili bilan tasdiqlangan band “Bajarildi” bo‘ladi.

## 5. Ishni bajarish tartibi va boshqaruv

1. Belgilangan yagona integratsiya branchida ishlash; yangi branch faqat texnik jihatdan majburiy bo‘lsa va oldindan kelishilgan bo‘lsa.
2. Mavjud foydali kodni saqlash, tarixiy branchlarni o‘chirmaslik.
3. Bir bosqichni imkon qadar oxirigacha bajarish; mayda status savollari bilan foydalanuvchini chalg‘itmaslik.
4. Bir xil tekshiruvni sababsiz qayta-qayta bajarmaslik; oldingi test dalilini ishlatish, faqat o‘zgarish ta’sir qilgan joyni qayta tekshirish.
5. Har bir kod o‘zgarishiga mos test yozish yoki mavjud testni yangilash.
6. Test bajarilmagan bo‘lsa, sababini ochiq yozish; taxminni natija sifatida ko‘rsatmaslik.
7. Foydalanuvchi kompyuteriga masofadan ulanish shart emas. Workstation-only testlar tayyor paket bilan foydalanuvchi tomonidan bajariladi.
8. Deploy, production DB migration, Render env/config o‘zgarishi, main merge va release uchun alohida aniq ruxsat kerak.
9. Rejadan tashqari prototip, parallel beta, alohida video editor yoki Studio AI serveriga majburiy media upload mexanizmi yaratilmaydi.
10. Har bir bosqich yakunida bitta jamlangan hisobot: bajarilgan ishlar, commitlar, test natijalari, dalillar, qolgan xatolar, risklar va keyingi bosqich.

## 6. Yakuniy mahsulotni qabul qilish mezonlari

Mahsulot faqat quyidagilarning barchasi bajarilganda tayyor deb hisoblanadi:

- Foydalanuvchi Desktop'ni Windows'ga toza o‘rnata oladi.
- Desktop Premiere Pro'ni aniqlaydi va Bridge bilan avtomatik, xavfsiz ulanadi.
- Foydalanuvchi Premiere ichidagi media materiallarini Studio AI orqali tahlil qila oladi; alohida video upload yoki file path kiritish talab qilinmaydi.
- AI yangi Premiere sequence yaratadi va haqiqiy tahrirlanadigan montajni joylashtiradi.
- Asl loyiha/sequence saqlanadi.
- Foydalanuvchi o‘zgarishlari saqlanadi, tiklanadi va AI qayta ishlashida ustidan yozilmaydi.
- AI Quality Inspector amaliy QC hisobotini beradi va tasdiqlangan repair action'larni Premiere'ga qo‘llaydi.
- Yakuniy renderni foydalanuvchi Premiere Pro'da o‘zi boshlaydi.
- Desktop litsenziya, qolgan vaqt/limit va foydalanish hisob-kitoblarini to‘g‘ri ko‘rsatadi.
- Web'dagi Desktop download tugmasi to‘g‘ri, versiyalangan installer beradi.
- UZ/RU/EN asosiy oqimlari ishlaydi.
- Xavfsizlik, offline/reconnect, installer va real Premiere testlari dalil bilan tasdiqlangan.
- Hech qanday critical/blocker xato qolmagan.

**Asosiy mahsulot ta’rifi:** Studio AI — Premiere Pro ichidagi materiallarni tahlil qilib, foydalanuvchi ko‘rib chiqishi va o‘zgartirishi uchun yangi professional montaj Timeline'ini yaratadigan AI montaj yordamchisi. Desktop — Premiere integratsiyasi, foydalanuvchi tahrirlarini saqlash va litsenziya/hisob-kitob uchun xizmat qiluvchi yordamchi ilova. Yakuniy montaj nazorati va render foydalanuvchining Premiere Pro dasturida qoladi.


## 7. Joriy implementatsiya holati (2026-11-25)

**1-bosqich: Premiere integratsiyasining ishonchli poydevori — davom etmoqda.**

Ushbu reja yaratilganidan keyingi birinchi kod o‘zgarishlari:
- Premiere CEP paneliga faol loyiha/sequence'ni tekshirish boshqaruvi qo‘shildi.
- Panel `inspectActiveSequence()` orqali Premiere host'dan read-only snapshot oladi va uni faqat autentifikatsiyalangan loopback Bridge'ga yuboradi.
- Desktop Bridge'da `POST /inspect` va `GET /inspection` endpointlari qo‘shildi. Snapshot schema, read-only bayroqlari, track/clip tuzilishi, vaqt qiymatlari va 2 MB hajm chegarasi tekshiriladi.
- Snapshot lokal Desktop Bridge xotirasida saqlanadi. Ushbu endpoint Cloud API'ga yubormaydi. Media yo‘llari faqat mahalliy Premiere-Desktop aloqa doirasida qoladi.
- Desktop Bridge'ni ishga tushirish uchun endi alohida media papkasini tanlash shart emas. Eski handoff preflight uchun source root ixtiyoriy qoladi.
- Snapshot validator, Bridge endpoint va CEP oqimi uchun regression testlar qo‘shildi.

**Hali bajarilmagan / tasdiqlanmagan:**
- Yangi testlar GitHub Actions'da bajarilmadi: runner ajratilmadi (`runner_id=0`, job steps yo‘q). Bu testlarning muvaffaqiyatsizligi emas, lekin PASS ham emas.
- Haqiqiy Premiere Pro jarayonida panel tugmasi, turli sequence/clip turlari va katta sequence tekshirilmagan.
- Snapshot hozircha Bridge jarayoni xotirasida; doimiy loyiha snapshot/version storage hali ulanmagan.
- Snapshot hali mavjud lokal AI media-analysis pipeline'iga ulanmagan.
- AI montajni Premiere ichida yangi native sequence sifatida yaratish hali bajarilmagan.
- Foydalanuvchi tahrirlarini farqlash va doimiy saqlash hali bajarilmagan.

**Keyingi texnik vazifa:** Premiere snapshot'dan lokal, xavfsiz media ingest/analysis job yaratish. Premiere'dan olingan media konteksti foydalanuvchidan alohida file path yoki media papkasi so‘ramasdan Desktop ichida qayta ishlanishi kerak. Media manzillari Cloud'ga yuborilmaydi. Shundan so‘ng AI montaj qarorlari yangi Premiere sequence'ga yoziladi; yakuniy render esa foydalanuvchi Premiere ichida boshlaydi.


### 7.1. Premiere -> Desktop lokal AI tahlil oqimi (2026-11-25, kodga qo‘shildi)

Oldingi bosqichdagi read-only snapshot endi faqat xotirada saqlanadigan diagnostika emas. Quyidagi oqim kodga ulandi:

1. Foydalanuvchi Premiere panelida **Analyze active Premiere project** tugmasini bosadi.
2. CEP panel faol sequence'dagi video/audio track va clip ma'lumotlarini read-only snapshot ko‘rinishida oladi.
3. Autentifikatsiyalangan loopback Bridge snapshot'ni tekshiradi va Desktop GUI'ga thread-safe navbat orqali uzatadi.
4. Desktop snapshot'dagi aniq media path'lardan foydalanib, faqat shu sequence'da qatnashgan fayllar uchun metadata index yaratadi. Butun disk/papka bo‘ylab ortiqcha media qidirilmaydi.
5. Premiere sequence'dagi media turli papka va disklarda joylashishi mumkin. Har bir aniq media faylining parent papkasi alohida read-only SOURCE root sifatida tasdiqlanadi; index faqat sequence'da ko‘rsatilgan fayllarni oladi. Butun disk yoki papka skan qilinmaydi. Offline, path'i yo‘q, symlink yoki tasdiqlanmagan SOURCE media holatlarida jarayon fail-closed to‘xtaydi.
6. Mavjud lokal AI auto-montaj pipeline'i shu index bilan fon oqimida ishlaydi va Premiere uchun FCP7 XML sequence tayyorlaydi.
7. Desktop foydalanuvchiga importni taklif qiladi. Desktop litsenziyani tekshiradi va foydalanuvchi roziligini oladi; Bridge XML manzillarini lokal fayllar hamda tahlil qilingan aniq SOURCE root bilan tekshiradi; Premiere paneli import oldidan yana yakuniy tasdiq so‘raydi.
8. Studio AI render qilmaydi. XML Premiere ichiga yangi sequence sifatida import qilinadi; foydalanuvchi Timeline'ni ko‘rib, o‘zgartiradi va renderni Premiere ichida o‘zi boshlaydi.

**Kiritilgan kod:**
- `gui_media.create_media_index(..., selected_paths=...)` faqat Premiere snapshot'dagi aniq media fayllarni indekslay oladi.
- Yangi `premiere_ingest.py` snapshot'dan lokal multi-root media index yaratadi; faqat Premiere ko‘rsatgan aniq fayllarni pinned FFprobe bilan tekshiradi va SOURCE/OUTPUT/TOOLS chegaralarini har bir manba uchun tasdiqlaydi.
- `analysis/source_paths.py` yangi multi-root absolute path yozuvlarini ham, eski bitta-root relative index formatini ham xavfsiz yechadi; scene analysis, audio sync va montage pipeline shu resolver'dan foydalanadi.
- Bridge inspection callback'i snapshot'ni Desktop GUI'ga uzatadi.
- GUI mavjud `run_auto_pipeline`ni fonda ishga tushiradi; natijada XML va hisobotlar output ichida hosil bo‘ladi.
- AI XML importi uchun alohida litsenziya + Desktop tasdig‘i + Premiere paneli tasdig‘i talab qilinadi.
- XML ichidagi barcha `file://` manzillar tekshiriladi va dinamik aniqlangan SOURCE roots tashqarisidagi media rad etiladi.

**Regression testlar qo‘shildi:** tanlangan fayllarnigina indekslash, SOURCE tashqarisidagi fayllarni rad etish, offline/nested media, SOURCE/OUTPUT overlap, Bridge callback, AI worker oqimi, import tasdig‘i va XML source-root cheklovi.

**Cheklovlar va hali isbotlanmagan joylar:**
- GitHub Actions job'lari yana runner ajratilmadi (`runner_id=0`, `steps=0`); shu sabab testlar PASS yoki FAIL deb baholanmaydi.
- Haqiqiy Premiere Pro va haqiqiy media fayllar bilan E2E bajarilmadi.
- Multi-root ingest kodi qo‘shildi: turli papka va volume'lardagi aniq Premiere media path'lari indekslanadi. Biroq test runner va haqiqiy Premiere sinovi hali natija bermagani uchun bu imkoniyat hozircha **Tekshirilmagan**; offline yoki SOURCE tashqarisidagi fayllar fail-closed rad etiladi.
- Mavjud AI pipeline'ning real tahlil sifati va Premiere XML import natijasi hali amaliy tekshiruvdan o‘tmagan.
- Foydalanuvchining Premiere ichidagi keyingi qo‘lda qilgan editlarini avtomatik kuzatish, versiyalash va qayta ochish hali alohida vazifa.
- Litsenziya muddati, foydalanish hisobi va xarajat/usage telemetriyasining Premiere ish jarayoni bilan yakuniy bog‘lanishi hali tugallanmagan.

**Keyingi bosqich:** Premiere import qilingan sequence'ni read-only snapshot orqali qayta o‘qib, Studio AI yaratgan boshlang‘ich Timeline bilan solishtirish; foydalanuvchi kiritgan farqlarni ajratish va versiyalangan lokal loyiha sifatida saqlash. Keyin litsenziya muddati, usage hisoblagichi va Desktop holat panelini shu loyiha sessiyasiga ulash.


### 7.2. Premiere Timeline versiyalarini lokal saqlash (2026-11-25, kodga qo‘shildi)

Foydalanuvchi Premiere ichida qo‘lda qilgan o‘zgarishlarni AI qayta ishga tushirmasdan alohida saqlashi uchun panelga **Save current Timeline version** boshqaruvi qo‘shildi.

- Yangi `POST /version` Bridge endpoint'i faqat read-only snapshot qabul qiladi; AI tahlil endpoint'idan alohida.
- Desktop snapshot'ni OUTPUT ichidagi `premiere-project-history.sqlite3` SQLite bazasiga saqlaydi.
- Har bir sequence uchun versiya raqami, vaqt, SHA-256 va snapshot saqlanadi.
- Bir xil snapshot qayta yuborilsa yangi versiya yaratmaydi.
- Oldingi snapshot bilan solishtirib qo‘shilgan, olib tashlangan va o‘zgargan clip'lar soni hamda track layout o‘zgarishi hisoblanadi.
- Premiere project path/name va sequence ID versiyalarni loyihalar hamda sequence'lar bo‘yicha ajratish uchun ishlatiladi.
- Media fayllar bazaga ko‘chirilmaydi; faqat Premiere'dan kelgan lokal path va timeline metadata saqlanadi. Hech qanday cloud upload yo‘q.
- AI tahlil tugmasi o‘z vazifasida qoladi; versiya saqlash tugmasi AI pipeline'ni qayta ishga tushirmaydi.

**Qo‘shilgan testlar:** SQLite qayta ochilganda tarix saqlanishi, bir xil snapshot uchun duplicate versiya yaratilmasligi, timing o‘zgarishini aniqlash, turli Premiere project'larni ajratish, invalid/mutable snapshot'ni rad etish, Bridge `/version` endpoint'i va CEP tugmasining alohida ishlashi.

**Aniq cheklov:** versiya avtomatik fon kuzatuvi bilan emas, foydalanuvchi Premiere panelidagi **Save current Timeline version** tugmasini bosganda saqlanadi. Hozircha eski versiyani Premiere'ga avtomatik qayta tiklash yo‘q. Versiyalarni ro‘yxatlash va tanlab tiklash UI'si keyingi bosqichda qilinadi.


### 7.3. Premiere Timeline avtomatik versiyalash (2026-11-26, kodga qo‘shildi)

Timeline tarixidagi qo‘lda saqlash cheklovini kamaytirish uchun CEP paneli Bridge bilan ulanganda faol Premiere sequence'ni avtomatik kuzatadi:

- Ulanish muvaffaqiyatli bo‘lganda birinchi read-only snapshot yuboriladi.
- Keyin har 30 soniyada `inspectActiveSequence()` orqali joriy holat o‘qilib, alohida `POST /version` endpoint'iga uzatiladi.
- Avtomatik kuzatuv AI tahlilni ishga tushirmaydi, XML import qilmaydi va Premiere loyiha/media fayllarini o‘zgartirmaydi.
- Desktop avvalgi `PremiereProjectStore.record_snapshot()` orqali SHA-256 bo‘yicha bir xil snapshotlarni deduplikatsiya qiladi; faqat mazmuni o‘zgargan timeline yangi versiya bo‘ladi.
- Foydalanuvchi **Save current Timeline version** tugmasi bilan navbatdagi 30 soniyani kutmasdan darhol snapshot yuborishi mumkin.
- Bridge uzilganda avtomatik kuzatuv taymeri to‘xtatiladi; qayta ulanganda yangidan boshlanadi. Eski ulanishdan kechikib qaytgan callback yangi pairing tokeni bilan snapshot yubora olmasligi uchun generation/token tekshiruvi bor.
- CEP regression testi avtomatik boshlang‘ich snapshot, davriy snapshot, alohida `/version` endpoint'i va AI `/inspect` oqimidan mustaqilligini tekshiradi.

**Holat:** kod va CEP regression testlari yangilandi. Oxirgi ko‘rinadigan PR checks oldingi commit `717595c` uchun Desktop Cloud Connector, Web checks, Web quality va Cloud API workflow'larida `failure` ko‘rsatdi, biroq to‘rtta jobning ham `steps=[]`; loglarni olish `BlobNotFound` bilan yakunlandi. Bu test assertion'lari bajarilib FAIL bo‘lganini isbotlamaydi, lekin PASS ham emas. Keyingi kod commit `2313b42` uchun hozircha PR workflow natijasi ko‘rinmadi. CEP client testi ushbu branchga push triggeri bor desktop integration workflow'ida bajarilishi kerak; uning PASS natijasi hali olinmagan. Haqiqiy Premiere Pro'da 30 soniyalik kuzatuv, katta sequence hajmi, uzilish/qayta ulanish va Desktop SQLite tarixiga yozilishi workstation E2E sinovida tasdiqlanishi kerak. Avtomatik kuzatuv 30 soniyalik intervalda ishlaydi, shuning uchun interval oralig‘ida tez-tez o‘zgartirilib qaytarilgan vaqtinchalik holatlar alohida versiya sifatida saqlanmasligi mumkin.


### 7.4. Timeline restore aniqligi va xavfsizligi (2026-11-26, kodga qo‘shildi)

- Har bir tiklash XML'i yangi UUID asosidagi sequence ID oladi; ketma-ket restore/import urinishlari bir xil statik sequence ID'ga tayanmaydi.
- Restore imkoniyati endi foydalanuvchiga aniq `best-effort` sifatida ko‘rsatiladi. U asosiy clip joylashuvi va in/out vaqtlarini qaytaradi, lekin effektlar, transitionlar, keyframe'lar, nested sequence metadata, source frame rate va audio channel mapping snapshotda saqlanmagan.
- Source va timeline duration farq qiladigan speed-changed kliplar xavfsizlik uchun rad etiladi.
- Desktop tarix oynasi ham, importdan oldingi tasdiq oynasi ham tiklash cheklovlarini ko‘rsatadi.
- Regression testlar har bir restore uchun unique sequence ID va restore limitation ro‘yxati mavjudligini tekshiradi.

**Holat:** kod va testlar branchga qo‘shildi. CI runnerda testlar hali PASS sifatida tasdiqlanmagan; Premiere Pro'da XML import va timeline fidelity ham hali real workstation sinovidan o‘tmagan. Bu funksiya to‘liq native Premiere project restore emas, faqat mavjud snapshot ma'lumotlaridan yangi basic sequence yaratishdir.


### 7.5. Timeline tarixida project/sequence identifikatsiyasi (2026-11-26, kodga qo‘shildi)

- Tarix endi faqat Premiere project'ning haqiqiy `project.path` qiymati va sequence'ning `sequence_id` qiymati mavjud bo‘lganda yoziladi.
- Saqlanmagan project yoki sequence ID aniqlanmagan holatda nomga yoki umumiy fallback kalitga suyanib turli project tarixlarini aralashtirish o‘rniga yozuv rad etiladi.
- Windows project path separatorlari bir xil ko‘rinishga normallashtiriladi, harf registri bir xil hisoblanadi.
- Regression testlar project path yo‘qligi va sequence ID yo‘qligida history write rad etilishini tekshiradi.
- CEP paneli ham `/version` so‘rovini yuborishdan oldin project path va sequence ID ni tekshiradi. Saqlanmagan project uchun har 30 soniyada xato yozuvlar/diagnostikalar yig‘ilmaydi; qo‘lda saqlashda foydalanuvchiga project'ni avval saqlash xabari chiqadi.

**Holat:** kod va testlar branchga qo‘shildi. Joriy head `23b87e6` uchun Desktop Cloud Connector, Web checks, Web quality va Cloud API workflow'lari `failure` ko‘rsatdi. To‘rtta jobning ham `steps` maydoni `null`, loglarni olish esa `BlobNotFound` bilan yakunlandi. Shuning uchun bu workflow'lar testlarni ishga tushirib FAIL qilganini ko‘rsatmaydi, ammo testlar bajarilib PASS bo‘lganini ham tasdiqlamaydi. `pytest`/CEP regression suite joriy kodda hali haqiqiy runnerda bajarilmagan.
