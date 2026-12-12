# Studio AI Diagnostic Agent

## Maqsad

Abdulloh test kompyuterida va keyinchalik foydalanuvchi qurilmalarida Studio AI, Adobe Premiere Pro, Media Encoder, Bridge va lokal muhit holatini takrorlanadigan usulda tekshirish. Bu modul Desktop Commander'ga muqobil masofaviy boshqaruv vositasi emas; u qurilmaning o'zida diagnostika bajarib, foydalanuvchi nazoratidagi hisobotni yaratadi.

## Arxitektura

1. **Local Collector**: read-only muhit ma'lumotlarini yig'adi.
2. **Test Runner**: faqat aniq ruxsat berilgan, izolyatsiyalangan sinovlarni bajaradi.
3. **Report Sanitizer**: yo'llar, fayl nomlari, hostname, username, process command line, token va media ma'lumotlarini hisobotdan chiqaradi.
4. **Report Export**: foydalanuvchi tanlagan joyga JSON hisobotini yozadi; mavjud fayl ustidan yozmaydi.
5. **Cloud Sync (keyingi bosqich)**: faqat aniq opt-in, allowlist metadata va autentifikatsiyalangan aloqa bilan.
6. **Admin/Personal Account**: kelajakda diagnostika holati, test tarixi va tasdiqlangan xatolarni ko'rsatadi.

## Diagnostika markazi va qaror darvozasi\n\n`studio-ai diagnostics --output <yangi-json-fayl>` buyrug‘i lokal snapshot va qaror hisobotini yaratadi. Hisobot har bir tekshiruvni `PASS`, `WARN`, `FAIL` yoki `NOT_RUN` sifatida belgilaydi. Qaror qoidasi: majburiy lokal shart yetishmasa `BLOCKED`; majburiy integratsiya tekshiruvi bajarilmagan bo‘lsa `HOLD`; barcha majburiy tekshiruvlar dalil bilan o‘tsa `GO`. `NOT_RUN` hech qachon `PASS` hisoblanmaydi. Dastlab Bridge, Desktop Agent pairing, Cloud auth, Premiere panel, synthetic loyiha round-trip va Media Encoder export tekshiruvlari `NOT_RUN` turadi.\n\n## 1-bosqichda mavjud

`wedding_editor.diagnostics.agent` read-only snapshot yaratadi: OS/Python versiyasi, arxitektura, Premiere Pro va Media Encoder o'rnatilgan versiyalari (Windows uninstall registry'dan faqat DisplayName/DisplayVersion), jarayonlarning faqat ishlayapti/ishlamayapti holati, FFmpeg/FFprobe mavjudligi. Hisobotda install path, host/user nomi, jarayon argumentlari, fayl nomlari yoki media kontenti bo'lmaydi. Tarmoq orqali hech narsa yuborilmaydi.

## Xavfsizlik chegaralari

- Original media va Premiere loyihalari ochilmaydi yoki o'zgartirilmaydi.
- Registry faqat o'qiladi; sozlama, startup entry yoki CEP konfiguratsiyasi o'zgartirilmaydi.
- Token, parol, environment variable, serial number va shaxsiy identifikator yig'ilmaydi.
- Hisobot avtomatik upload qilinmaydi.
- Collector fon rejimida o'z-o'zidan ishga tushmaydi.
- Har qanday faol E2E test synthetic fixture va alohida output papkasi bilan bajariladi.
- Agentni o'rnatish, auto-start, remote command yoki Cloud upload alohida xavfsizlik ko'rigi va foydalanuvchi roziligini talab qiladi.

## Keyingi bosqichlar

1. Diagnostika markazining qaror hisobotini va `PASS/WARN/FAIL/NOT_RUN` contract testlarini yakunlash.
2. Abdulloh kompyuterida mahalliy diagnostika va hisobotni tekshirish.
3. Bridge localhost health check, CEP extension mavjudligi va Desktop Agent holatini secretsiz aniqlash.
4. Synthetic Premiere project bilan read-only preflight va foydalanuvchi tasdiqli E2E sinovlari.
5. Media Encoder export testini alohida output papkada bajarish.
6. Opt-in Cloud report upload: allowlist schema, TLS, auth, idempotency, retention va user-visible consent.

## Qabul mezonlari

- Windows va non-Windows muhitida collector crash qilmaydi.
- Hisobot schema versiyalangan va deterministik privacy allowlist bilan cheklangan.
- Mavjud report fayli hech qachon overwrite qilinmaydi.
- Unit testlar hostname, username, path, command line, credential yoki media ma'lumotlari hisobotga tushmasligini tekshiradi.
- Real Premiere/Encoder PASS faqat Abdulloh qurilmasida dalil bilan tasdiqlangandan keyin belgilanadi.
