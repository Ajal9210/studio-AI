# KARIMOV PRODUCTION AI EDITOR: OpenCode loyiha qoidalari

## Mahsulot maqsadi
Bu loyiha bitta universal AI video editor. Sakkiz kreativ profil bitta umumiy AI Core orqali ishlaydi:
1. AI Wedding
2. AI Commercial
3. AI Product
4. AI Social Media
5. AI Automotive
6. AI Motion Design
7. AI Events
8. AI Custom

Foydalanuvchi media tanlaydi, profilni belgilaydi va START bosadi. AI tahlil, sync, creative planning, timeline, QC va eksportga tayyorlashni mustaqil bajarishi kerak. Premiere Pro keyingi montaj/delivery muhiti, AI Core o'rnini bosmaydi.

## Ishlash usuli
- Avval `docs/ai-core-roadmap-v1.md` va `docs/ai-core-phase1-design.md` ni o'qi.
- Birinchi ustuvorlik: Phase 1 AI Core Orchestrator. Mavjud modullarni qayta yozma; ularni kichik adapterlar orqali muvofiqlashtir.
- Mavjud `run_auto_pipeline` yo'lini moslik uchun saqla. Yangi orchestrator isbotlanmaguncha eski oqimni almashtirma.
- Avval reja va dalil, keyin kichik implementatsiya, keyin tegishli test. Noaniq talab bo'lsa savol ber.
- Har bir natijani PASS / FAIL / NOT VERIFIED deb dalil bilan ajrat.
- Foydalanuvchiga o'zbek tilida hisobot ber.

## ASL MEDIA UCHUN QAT'IY HIMOYA
- Asl foto, video, audio, kamera yozuvlari va Premiere `.prproj` fayllari faqat o'qiladi.
- Asl fayllarni o'chirish, ko'chirish, nomini o'zgartirish, ustidan yozish, qayta kodlash yoki tahrirlash mutlaqo taqiqlanadi.
- Hech qachon asl media papkalarini ommaviy skanerlama. F:\ arxivlariga tegma.
- Barcha testlar faqat sintetik media yoki maxsus ajratilgan test nusxalari bilan.
- Barcha natijalar yangi, noyob OUTPUT papkasiga yozilsin. Mavjud fayl ustidan yozilmasin.
- Manba SHA-256 qiymatlarini o'zgarishdan oldin va keyin solishtir.
- Media fayllarni hech qachon tashqi AI/provider/cloud xizmatiga yuborma. Tashqi modelga faqat kod, metadata yoki maxfiy bo'lmagan matn yuborilishi mumkin, va loyiha maxfiylik qoidalariga rioya qilinsin.

## Kompyuter va Premiere xavfsizligi
- Asosiy kompyuterda foydalanuvchi ishlayotgan Premiere, Media Encoder yoki boshqa jarayonlarni yopma, qayta ishga tushirma va to'xtatma.
- Ochiq/unsaved Premiere loyihasini saqlama, yopma yoki o'zgartirma.
- Real media bilan render, real Premiere import yoki GUI avtomatlashtirishni aniq ruxsatsiz bajarma.
- Og'ir full-suite test, benchmark yoki renderni foydalanuvchi faol montaj qilayotgan vaqtda boshlama.
- Abdulloh test kompyuterida ham faqat sintetik testlar; zaif apparatda render qilma.

## Kod o'zgartirish tartibi
- Repository'da `.git` yo'qligi tasdiqlangan. Git rollback bor deb taxmin qilma.
- Mavjud faylni o'zgartirishdan oldin aniq fayl ro'yxatini ko'rsat, timestamp bilan backup yarat va backup/source SHA-256 mosligini tekshir.
- O'zgarishlarni kichik va additive qil. Bir vaqtning o'zida ko'p modulni refaktor qilma.
- SOURCE/OUTPUT/TOOLS path siyosatini buzma. SOURCE hech qachon writable bo'lmasin.
- SafeWriter, ManifestSession, Pydantic kontraktlari va no-clobber tamoyillarini chetlab o'tma.
- Testlarda synthetic fixture ishlat; real mijoz media yo'llarini fixture yoki logga kiritma.
- Test/lint/type-check buyruqlarini avval tor doirada ishga tushir. Katta testlar oldidan foydalanuvchi faoliyatini tekshir.
- Mavjud testlar, public API, eski profile ID va saqlangan project formatlari bilan backwards compatibility saqlansin.
- Yangi dependency qo'shish, package o'rnatish/yangilash, tizim sozlamasini o'zgartirish yoki fayllarni o'chirishdan oldin alohida ruxsat ol.

## AI halolligi va mahsulot sifati
- Hozirgi heuristikani semantic AI deb ko'rsatma.
- Avtomatik audio timeline alignment, beat-aware editing, face identity tracking, full Motion Design yoki Premiere render control amalga oshirilgan deb aytma, toki kod va test bilan isbotlanmaguncha.
- Har bir AI qarorida confidence/evidence bo'lishi kerak; noaniq holatni user review ga yubor.
- Yo'q voqeani, odamni yoki kadrni haqiqiy yozuvdek yasama. Generative asset alohida saqlansin va aniq belgilansin.
- Yetishmayotgan imkoniyatlarni inventar qil, lekin yuklab olish/o'rnatishni faqat zarurati, manbasi va ruxsati aniqlangandan keyin bajar.

## OpenCode agent ish tartibi
- Default agent `plan`: birinchi bosqichda faqat o'qish va rejalashtirish.
- Kod yozish uchun `build` agentiga o'tishdan oldin aniq fayllar va o'zgarishlar rejasini tuz.
- Edit va shell permission so'rovlarini avtomatik tasdiqlama; `--auto` ishlatma.
- Tashqi katalog, credentials, `.env`, auth.json yoki service tokenlarini o'qima va hech qachon log/chiqishga chiqarma.
- Plugin xatosi yoki model timeout bo'lsa, mavjud konfiguratsiya va loglardan sababni aniqlab, foydalanuvchiga aniq tushuntir. Maxfiy tokenlarni ko'rsatma.
- Har bir ish yakunida: o'zgargan fayllar, backup/hash dalili, test natijalari, qolgan xavflar va keyingi qadamni yoz.
