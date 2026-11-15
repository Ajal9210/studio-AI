# C7 — AI montajni inson montaji bilan taqqoslash protokoli

**Holat:** protokol va metadata evaluator’ning birinchi texnik metrikalari tayyor; real media benchmark hali bajarilmagan.
**Versiya:** 1.0
**Bog‘liq modul:** `wedding_editor.analysis.evaluation`

## 1. Maqsad va chegaralar

C7 maqsadi AI montaj qarorlarini inson montajchisi tayyorlagan reference edit bilan bir xil material, profil va topshiriq sharoitida taqqoslashdir. Bu protokol AI insondan yaxshiroq degan xulosani oldindan qabul qilmaydi. Natija profil, material turi va baholovchi kelishuviga qarab alohida talqin qilinadi.

Evaluator shot ID set overlap’ini (precision/recall/F1/Jaccard), ordered-shot LCS similarity’ni, frame toleransli cut timing deviation’ni, timeline strukturasi va berilgan source hash mapping’larini tekshiradi. U semantik mazmun, hikoya ravonligi, emotsional ta’sir, rang didi yoki audio miks sifatini avtomatik baholamaydi. Shu sabab C7 protokoli metrikalarni blind inson rubrikasi bilan to‘ldiradi.

## 2. Dataset birligi va manifest

Har bir benchmark case quyidagilarni qayd etadi:
- `case_id`: shaxs yoki mijozni aniqlamaydigan tasodifiy identifikator.
- `profile_id`: yetti creative profile’dan bittasi.
- `brief_version`: montaj topshirig‘i va uning versiyasi.
- `source_asset_ids`: lokal manifestdagi anonim asset ID’lar; absolute path yoki shaxsiy ma’lumot hisobotga kiritilmaydi.
- `source_hashes`: read-only jarayonda olingan SHA-256 qiymatlari; source integrity taqqoslash uchun.
- `human_edit_id` va `ai_edit_id`: bir xil case uchun alohida natija identifikatorlari.
- `reference_editor_id`: pseudonim; faqat zarur bo‘lsa alohida himoyalangan mapping’da saqlanadi.
- `tool_version`, `profile_config_version`, `evaluator_schema` va `created_at`.
- `consent_status` va `retention_until`: material egasining roziligi va saqlash muddati.

Manifestning o‘zi media fayllarni ko‘chirmaydi, yuklamaydi yoki ochmaydi. Haqiqiy benchmark uchun material egasining aniq ruxsati, lokal source root, ruxsat etilgan read-only hash olish tartibi va saqlash muddati oldindan tasdiqlanadi. Cloud transfer default bo‘yicha taqiqlanadi.

## 3. Taqqoslash shartlari

1. AI va inson montaji aynan bir xil source asset’lar, brief, target duration va creative profile’dan foydalanadi.
2. Inson montajchisi AI tanlovini ko‘rmaydi; AI pipeline inson reference edit’ini ko‘rmaydi.
3. Review nusxalari tasodifiy A/B yorliqlari bilan beriladi; baholovchilar qaysi biri AI ekanini bilmaydi.
4. Render codec, resolution, frame rate, audio loudness target va playback sharoiti tenglashtiriladi.
5. Har bir profil bo‘yicha alohida natija chiqariladi; turli profillar bitta umumiy ballga aralashtirilmaydi.
6. Baholovchilar kamida ikki mustaqil reviewer bo‘lishi maqsadga muvofiq. Kelishmovchilik saqlanadi va median/kelishuv statistikasi bilan ko‘rsatiladi; kelishmovchilik yashirilmaydi.
7. Benchmarkdan chiqarib tashlangan case’lar va sabablar audit jurnalida qayd etiladi.

## 4. Inson baholash rubrikasi

Har bir ko‘rsatkich 1–5 oralig‘ida baholanadi. 1 — jiddiy muammo, 3 — qabul qilsa bo‘ladigan, 5 — juda yaxshi. Baholovchi har bir 1 yoki 2 ball uchun qisqa sabab yozadi.

| O‘lchov | Nima baholanadi |
|---|---|
| Brief/profile fit | Montaj topshiriq va tanlangan profil maqsadiga mosmi? |
| Story/coherence | Kadrlar ketma-ketligi tushunarli va mantiqiymi? |
| Shot relevance | Tanlangan kadrlar mazmunan kerakli voqea/mahsulotni ko‘rsatadimi? |
| Pacing | Kadr davomiyligi va umumiy ritm maqsadga mosmi? |
| Continuity | Harakat, rakurs, joy va vaqt uzluksizligi saqlanganmi? |
| Visual quality | Fokus, ekspozitsiya, rang va kompozitsiya qoniqarlimi? |
| Audio quality | Dialog, original audio, musiqa va SFX balansi qoniqarlimi? |
| Emotional/brand impact | Wedding/event’da emotsiya; commercial/product’da brend yoki mahsulot ta’siri yetarlimi? |
| Overall preference | Qaysi variant brief uchun yaxshiroq va nima sababdan? |

Har bir case uchun reviewer A/B tanlovi, har bir o‘lchov ballari, ishonch darajasi (low/medium/high) va izohni qayd etadi. Overall preference majburiy tanlov: A, B yoki tie.

## 5. Hisoblash va hisobot

- Shot set overlap: precision, recall, F1, Jaccard.
- Ordered-shot similarity: longest common subsequence (LCS) asosida ordered precision/recall/F1 va order similarity.
- Cut timing: tolerance ichida ketma-ket boundary matching, matched/unmatched count, precision/recall/F1, mean/max absolute frame error va signed bias.
- Timeline integrity: gap count/frame, unmatched overlap, transition overlap mismatch, pacing compliance, missing profile roles, linked audio alignment failures.
- Source integrity: before/after hash mapping’da o‘zgargan yoki yo‘qolgan asset ID’lar.
- Human review: har bir rubrika bo‘yicha median, A/B preference ulushi, reviewerlararo pairwise agreement va umumiy case’lar bo‘yicha pairwise Cohen kappa.
- Case exclusion rate va uning sabablari.
- Profile kesimida alohida summary; umumiy agregat faqat sample soni va profil tarkibi ko‘rsatilganda.

Set overlap va ordered-shot LCS metrikalari bir-birini to‘ldiradi: birinchisi kadr tarkibini, ikkinchisi ketma-ketlikni o‘lchaydi. Cut timing metrikasi faqat metadata’dagi clip boundary frame’larini solishtiradi; audio waveform sync yoki beat alignment’ni o‘lchamaydi.

## 6. Dastlabki release gate

- Source integrity bo‘yicha o‘zgarish aniqlansa, benchmark case avtomatik muvaffaqiyatsiz va sabab tekshirilmaguncha bloklanadi.
- Structural hard failure: main track gap, unmatched overlap, transition mismatch yoki linked audio alignment failure bo‘lsa, case technical fail.
- Yetishmayotgan profile track role case’ni fail qiladi yoki profile template’ning o‘zi qayta ko‘rib chiqiladi.
- Human review’da brief/profile fit yoki overall quality mediani 3 dan past bo‘lsa, natija production-ready deb belgilanmaydi.
- AI va human preference farqi statistik jihatdan yetarli sample bo‘lmaguncha mahsulot marketing da’vosi sifatida ishlatilmaydi.
- Minimal sample soni va statistik ishonch chegarasi pilot dataset hajmi ma’lum bo‘lgach belgilanadi; hozir raqam uydirilmaydi.

## 7. Xavfsizlik va ruxsat darvozalari

- Hozirgi C7 ishi faqat metodologiya hujjati. Hech qanday source foto/video yoki Premiere project ochilmadi.
- Real benchmark boshlanishidan oldin foydalanuvchi case’lar, source root, reference edit, hash inventory va render/review amallarini alohida tasdiqlashi kerak.
- Asl media read-only qoladi; barcha proxy/render/review nusxalari `E:\Wedding_Editor_Output` ostida no-clobber nomlar bilan yaratiladi.
- Media cloud’ga yuborilmaydi. Benchmark manifestida mijoz nomi, yuz/ovoz identifikatori yoki boshqa keraksiz shaxsiy ma’lumot saqlanmaydi.
- Ruxsat bekor qilinsa, yangi tahlil to‘xtatiladi; saqlash va o‘chirish talablari material egasi bilan kelishilgan retention siyosatiga muvofiq bajariladi.

## 8. Hozirgi texnik holat va keyingi ishlar

- `src/wedding_editor/analysis/benchmark.py` da Pydantic manifest va blind-review contract’lari mavjud.
- Manifest consent status `granted` bo‘lishini, timezone-aware timestamp’larni, asset ID/hash to‘liq mosligini, SHA-256 formatini va retention muddatini tekshiradi. Absolute source path modeli ichida qabul qilinmaydi.
- Blind review A/B variantlarini, sakkizta 1–5 ball mezonini, A/B/tie tanlovini, ishonch darajasini va past ball uchun izohni qabul qiladi. AI/human mapping review modeliga kiritilmaydi.
- create_blind_review_assignment() reviewer uchun opaque variant ID’li packet va alohida private identity key yaratadi. Reviewer packet’ida haqiqiy edit ID yoki AI/human yorlig‘i bo‘lmaydi.
- analysis/benchmark_io.py packet va private key’ni SafeWriter orqali alohida papkalarga, no-clobber rejimida yozadi; ikkala fayl SHA-256 tekshiruvli commit manifesti bilan yakunlanadi.
- load_blind_review_packet() faqat reviewer paketini o‘qiydi. reveal_blind_review_identity_key() kamida ikki mustaqil reviewerning mos natijasi kelmaguncha AI/human kalitini ochmaydi.
- export_blind_review_packet() faqat reviewer packet’ini JSON qiladi; import_blind_review_result() strict schema bilan review JSON’ni tekshiradi. Identity key reviewerga yuborilmaydi.
- `tests/unit/test_benchmark.py`: 8 passed.
- summarize_blind_reviews() A/B/tie preference soni, rubrika medianlari, reviewerlararo pairwise agreement va review qamrovini hisoblaydi.
- tests/unit/test_benchmark.py: 11 passed.
- Reviewerlararo weighted kappa, ordered-shot/cut timing metrikalari va pilot benchmark hali bajarilmagan.
- Pilot benchmark faqat aniq ruxsatdan keyin; avval synthetic case’lar bilan format va workflow sinovdan o‘tkaziladi.
