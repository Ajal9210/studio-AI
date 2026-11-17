# Studio AI beta va asosiy modullar: test/audit hisoboti

Sana: 2026-11-17
Tekshirilgan branch: `beta/windows-desktop-distribution`
Tekshirilgan commit: `0f22f04fa4757c869601096796e2ae9c58682395`
Taqqoslash: `main` branch beta uchun ajdod; beta `main`dan 496 commit oldinda va 0 commit ortda.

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

### P1: Windows paketida Wedding AI YAML konfiguratsiyasi yo‘q
`src/wedding_editor/wedding_scenario.py` canonical faylni `configs/wedding_montage_scenario.yaml` dan yuklaydi. `distribution/StudioAI.spec` esa `creative_profiles.yaml`, locale fayllari va FFmpeg lock faylini qo‘shadi, lekin Wedding AI YAML faylini `datas` ro‘yxatiga qo‘shmaydi. Wedding AI loader paket ichidan chaqiriladigan bo‘lsa, packaged build konfiguratsiyani topolmasligi mumkin. Buni paketlash testida tuzatish va tekshirish kerak.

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
