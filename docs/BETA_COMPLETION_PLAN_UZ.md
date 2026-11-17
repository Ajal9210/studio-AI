# Studio AI: beta yakunlash va chiqarish rejasi

**Ishchi branch:** `beta/windows-desktop-distribution`  
**Asosiy qoida:** original media faqat o‘qiladi. Manba fayllar ko‘chirilmaydi, nomi o‘zgartirilmaydi, ustidan yozilmaydi va Cloud’ga yuborilmaydi.  
**Chiqarish siyosati:** beta tekshiruvlari tugamaguncha `main` ga merge, ommaviy release va production deploy yo‘q.

## 1. Beta uchun bloklovchi ishlar

| Ustuvorlik | Ish | Hozirgi dalil / holat | Yakun mezoni |
|---|---|---|---|
| P0 | Premiere Bridge tokenini ko‘rsatish | Token endi clipboard bilan birga alohida oynada ham ko‘rsatiladi; test qo‘shildi | Windows’da real Premiere CEP paneli tokenni qabul qiladi, bridge ping va XML handoff sinovdan o‘tadi |
| P0 | Studio Cloud API manzilini avtomatik topish | `/.well-known/studio-ai.json` discovery endpoint qo‘shildi | Beta web deploydan keyin desktop API URL kiritmasdan topadi, login, device register va heartbeat ishlaydi |
| P0 | Cloud API production konfiguratsiyasi | Render API hozir `DATABASE_URL` yo‘qligi sababli ishga tushmaydi | Maxfiy sozlamalar Render’da to‘g‘ri kiritiladi, migration va readiness tekshiruvi muvaffaqiyatli |
| P0 | Diagnostikani avtomatlashtirish | Xavfsiz allowlist diagnostika lokal navbatga yoziladi va sessiya mavjud bo‘lsa yuborishga urinadi | API javobi qabul qilinadi, admin panelda ko‘rinadi; yo‘qolgan tarmoqda navbat saqlanadi |
| P0 | Testerning birinchi ishga tushirish oqimi | Loyiha yaratish/ochish va original media papkasini tanlash kodi mavjud | Toza Windows o‘rnatishida 3 qadamdan ortiq qo‘lda sozlash talab qilinmaydi; media indeks avtomatik |
| P0 | Original media himoyasi | SOURCE/OUTPUT policy va testlar mavjud | Testlar manba fayl hashlarini ish oldi/keyin solishtiradi; barcha chiqishlar OUTPUT ichida |

## 2. Desktop va montaj dvigateli

1. Birinchi ishga tushirish oynasi: loyiha yaratish/ochish, profil tanlash, media papkasini tanlash.
2. Media indekslash: progress, bekor qilish, qayta davom ettirish, takroriy fayllarni xavfsiz aniqlash.
3. Avtomatik montaj: sahna aniqlash, sifat reytingi, kamera sinxronlash, beat/speech-aware kesish, review gate.
4. Audio: musiqa tahlili, dialogni saqlash, audio balans va miks.
5. Motion/title: subtitr, sarlavha, motion presetlar va animatsiya.
6. Render: format/FPS/aspect ratio, preview, yakuniy render, xatoda davom ettirish.
7. Premiere: CEP o‘rnatish yo‘riqnomasi, pairing, ping, importni foydalanuvchi tasdiqlashi, natijani qayta tekshirish.
8. Zamonaviy UI: modul kartalari va uch holat: ishlaydi, qisman/jarayonda, mavjud emas/o‘chirilgan.

**Muhim:** profil konfiguratsiyasi yoki UI tugmasi funksiyaning to‘liq ishlashini isbotlamaydi. Har modul real media emas, avval synthetic fixture bilan; keyin foydalanuvchi ruxsat bergan test media bilan tekshiriladi.

## 3. Cloud, sayt va Admin

1. Web: ro‘yxatdan o‘tish, login, email tasdiqlash, sessiya, hisobni tiklash.
2. Desktop discovery: web origin orqali API manzilini topish; foydalanuvchidan API URL so‘ralmaydi.
3. API: production DB, migration, health/readiness, CORS, secret rotation, rate limiting.
4. Qurilmalar: desktop ro‘yxatdan o‘tishi, heartbeat, bekor qilish.
5. Diagnostika: faqat allowlist maydonlari; traceback, token, yo‘l, media va loyiha nomi yuborilmaydi.
6. Admin: foydalanuvchi, qurilma, xatolar, support, litsenziya, tariflar, audit va tizim holati.
7. To‘lov: provider, webhook imzosi, invoice va obunani bekor qilish. To‘lov integratsiyasi tekshirilmaguncha tariflar sotuvga ochilmaydi.

## 4. Tariflar va modullar

- **Avtomatik montaj:** asosiy avtomatlashtirilgan montaj imkoniyatlari.
- **Reklama montaji:** reklama, mahsulot va brend ish oqimlari.
- **Studio Full:** ishlab turgan barcha modullar.
- **Custom:** mijoz tanlagan modullar bo‘yicha hisoblangan narx.

Har tarif uchun modul huquqlari server tomonda tekshiriladi. Custom narx formulasi, modul narxlari, valyuta, soliq va billing davri Admin orqali boshqariladi. Ishlamaydigan modul tarifga “tayyor” deb kiritilmaydi.

## 5. Installer va tarqatish

- Windows x64 installer va portable paket.
- Uzbek standart til; English/Russian ixtiyoriy.
- Desktop shortcut ixtiyoriy, Start Menu yorlig‘i mavjud.
- Toza Windows VM’da install, launch, update, uninstall va qayta install sinovi.
- FFmpeg/FFprobe versiyasi va litsenziya hujjatlari.
- Artifact checksum va imzolash siyosati.

## 6. Test va beta qabul mezonlari

| Test darajasi | Qabul mezoni |
|---|---|
| Unit | barcha unit testlar yashil |
| Integration | desktop, API, DB va web kontraktlari mos |
| Security | source immutability, token saqlash, API auth, diagnostics privacy |
| Packaging | installer va portable paket ochiladi, ishga tushadi |
| Manual Windows | yangi foydalanuvchi oqimi boshidan oxirigacha |
| Premiere | CEP panel real Premiere ichida pairing va importni bajaradi |
| Cloud | real beta API login, device heartbeat va diagnostics qabul qiladi |
| Beta acceptance | kamida 3 xil loyiha profili va turli media to‘plamlarida takroriy test |

## 7. Ish bosqichlari va ketma-ketligi

1. **P0 stabilizatsiya:** Bridge, Cloud discovery/login, diagnostika, media tanlash va original media himoyasi.
2. **P1 real beta oqimi:** installer, birinchi ishga tushirish, avtomatik montaj, Premiere handoff.
3. **P2 Cloud/DB/Admin:** production konfiguratsiya, migration, Admin hisobotlari va litsenziyalar.
4. **P3 monetizatsiya:** 4 tarif, custom modul narxlash va billing.
5. **P4 mahsulot sifati:** UI redesign, localization, updater, accessibility va performance.
6. **P5 beta qabul:** toza Windows o‘rnatish, real Premiere, Cloud va yakuniy regression.

## 8. Hozirgi bajarilgan o‘zgarishlar

- Premiere pairing tokeni endi faqat clipboard’ga tashlab qo‘yilmaydi: alohida ko‘rinadigan oynada ham chiqariladi.
- Token ko‘rsatilishini tekshiruvchi GUI testi qo‘shildi.
- Desktop uchun `/.well-known/studio-ai.json` API discovery endpoint qo‘shildi.
- Bu o‘zgarishlar beta branchga yozildi. CI natijasi va real Windows/Premiere/Cloud tekshiruvi hali alohida tasdiqlanishi shart.

## 9. Tashqi bloklovchilar

- Render API’da `DATABASE_URL` yo‘q; API live holatga chiqmaydi.
- Web/API xizmatlari beta branchga yo‘naltirilmaganligi sababli yangi discovery endpoint live saytda ko‘rinmaydi.
- Premiere CEP panelni real Windows + Premiere muhitida tekshirish talab qilinadi.
- Bu bloklovchilarni koddagi o‘zgarish bilan “bajarildi” deb belgilash mumkin emas.
