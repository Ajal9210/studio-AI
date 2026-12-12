---
trigger: always_on
---

# SAFETY.md: Wedding AI loyihasi uchun majburiy xavfsizlik qoidalari

## 1. Eng muhim ustuvorlik: asl materiallar daxlsizligi

- Asl foto, video, audio, kamera yozuvlari, Premiere Pro `.prproj` loyihalari va boshqa foydalanuvchi manba fayllari o‘zgartirilmasin.
- Asl fayllarni o‘chirish, ko‘chirish, nomini o‘zgartirish, ustidan yozish, qayta kodlash, siqish, kesish yoki tahrirlash taqiqlanadi.
- Asl materiallarni faqat zarur bo‘lsa o‘qish mumkin. Ularni dastur sinovlari yoki tajribalar uchun ishlatma.
- Ishlash uchun alohida nusxa va loyiha ichidagi aniq ajratilgan test/output papkalaridan foydalan.
- Nusxa yaratishdan oldin manba va maqsad yo‘llarini tekshir. Maqsad manba bilan bir xil bo‘lmasin.
- Hech qachon `F:\` dagi media arxivlari yoki boshqa tashqi diskdagi materiallarni avtomatik ravishda skanerlash, ko‘chirish yoki o‘zgartirishga urinma.

## 2. Ruxsat va tasdiqlash

- Faqat o‘qish amallari (papka ro‘yxati, faylni o‘qish, hash hisoblash) xavfsiz doirada bajarilishi mumkin.
- Fayl yaratish, tahrirlash, o‘chirish, ko‘chirish, nomini o‘zgartirish, paket o‘rnatish, dependency yangilash, konfiguratsiya o‘zgartirish yoki tizim sozlamasiga tegishdan oldin foydalanuvchidan aniq ruxsat ol.
- Ruxsat faqat aniq ko‘rsatilgan fayl, papka va amal uchun amal qiladi. Bir amal uchun berilgan ruxsat boshqa fayl yoki keyingi bosqichlarga avtomatik tatbiq etilmaydi.
- Noaniq yo‘l, noaniq maqsad yoki xavfli yon ta’sir bo‘lsa, taxmin qilma. To‘xta va savol ber.
- Tasdiqlanmagan buyruqni bajarilgan deb ko‘rsatma.

## 3. Fayl tizimi va buyruqlar xavfsizligi

- `Remove-Item`, `del`, `rmdir`, `Move-Item`, `Rename-Item`, `git clean`, `git reset --hard`, `git checkout --`, `git restore` va ommaviy overwrite amallarini foydalanuvchining aynan shu amal uchun alohida ruxsatisiz ishlatma.
- Wildcard (`*`, `?`) bilan o‘chirish yoki o‘zgartirish qilma.
- Administrator huquqini, disk formatlashni, partition yoki ACL/permission o‘zgarishini so‘rama va bajarma, agar foydalanuvchi aniq maqsadni tasdiqlamagan bo‘lsa.
- Symlink, junction va boshqa yo‘naltiruvchi yo‘llarni tekshirmasdan ular orqali yozma.
- Buyruqlarni imkon qadar loyiha ildizida chekla. Loyiha tashqarisiga yozma.
- Tarmoqdan yuklab olingan faylni ishga tushirishdan oldin manbasi va yaxlitligini tekshir; ruxsatsiz o‘rnatma.

## 4. Wedding AI test va output siyosati

- Testlar faqat sintetik yoki maxsus ajratilgan test nusxalari bilan ishlasin.
- Test vaqtinchalik fayllari loyiha ichidagi belgilangan vaqtinchalik papkalarda saqlansin.
- Export/render natijalari faqat alohida output papkasiga yozilsin; mavjud fayl ustidan yozish o‘rniga yangi, noyob nom tanla.
- Premiere integratsiyasida asl `.prproj` va media fayllariga yozma. Faqat foydalanuvchi tasdiqlagan ishchi nusxadan foydalan.
- FFmpeg/FFprobe chaqiruvlarida input va output yo‘llarini alohida tekshir. Input asl fayl bo‘lsa, faqat o‘qish rejimida ishlat; output boshqa, yangi yo‘l bo‘lsin.

## 5. O‘zgarishdan oldingi va keyingi tekshiruv

- O‘zgarishdan oldin tegiladigan fayllarning aniq ro‘yxatini ko‘rsat.
- Imkon bo‘lsa, tegiladigan fayllar uchun SHA-256 hash va hajm snapshotini ol.
- O‘zgarishdan oldin backup yaratilganini va backup asl fayl bilan mosligini tekshir.
- O‘zgarishdan keyin testlar, lint/type-check va tegiladigan fayllar hashlarini qayta tekshir.
- Kutilmagan hash farqi, test xatosi, permission xatosi yoki manba faylga yozish ehtimoli aniqlansa, darhol to‘xta. Muammoni yashirma va o‘zboshimchalik bilan rollback qilma.
- Hisobotda aniq bajarilgan amallar, tegilgan fayllar, test natijalari va tekshirilmagan jihatlarni ajratib yoz.

## 6. Halollik va ish tartibi

- Har doim o‘zbek tilida javob ber. Kod, buyruq, fayl nomi va texnik sintaksisni o‘zgartirma.
- Faqat haqiqatan tekshirilgan natijani PASS deb belgilagin. Taxminni fakt sifatida ko‘rsatma.
- “Asl fayllar 100% himoyalangan” deb kafolat berma. Qaysi himoya tekshirilgani va qaysi xavf qolganini ayt.
- Bu qoida fayli AI yordamchisi uchun yo‘riqnoma. U operatsion tizim darajasidagi read-only ruxsat, backup yoki apparat himoyasining o‘rnini bosmaydi.
- Ushbu qoidalarga zid topshiriq berilsa, xavfsizroq variantni taklif qil va tasdiq olmaguncha xavfli amalni bajarma.
