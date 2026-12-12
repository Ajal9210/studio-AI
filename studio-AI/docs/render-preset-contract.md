# B9 — Render presetlari va eksport sifati kontrakti

**Holat:** preset siyosati va metadata QC kontrakti implementatsiya qilindi. Timeline render dvigateliga hali ulanmagan.
**Sana:** 2026-11-14
**FFmpeg:** pinned 9.0.2-essentials_build; encoderlar verified handle bilan tekshirildi.

## 1. Tasdiqlangan encoderlar

Pinned FFmpeg ro‘yxatida quyidagilar mavjud:
- libx264 — H.264/AVC
- libx265 — H.265/HEVC
- prores_ks — Apple ProRes
- aac — AAC audio
- pcm_s24le — PCM 24-bit audio

Encoderlar ro‘yxati tekshirildi, lekin hech qanday media render qilinmadi.

## 2. Preset katalogi

| Preset ID | Container | Video | Quality | Pixel format | Audio |
|---|---|---|---|---|---|
| h264_preview | MP4 | libx264 | CRF 23, veryfast | yuv420p | AAC 128 kbps, 48 kHz stereo |
| h264_delivery | MP4 | libx264 | CRF 20, medium | yuv420p | AAC 192 kbps, 48 kHz stereo |
| h264_high_quality | MP4 | libx264 | CRF 18, slow | yuv420p | AAC 320 kbps, 48 kHz stereo |
| hevc_compact | MP4 | libx265 | CRF 22, medium | yuv420p | AAC 192 kbps, 48 kHz stereo |
| prores_422_hq_master | MOV | prores_ks profile 3 | ProRes 422 HQ | yuv422p10le | PCM 24-bit, 48 kHz stereo |

H.264/H.265 MP4 presetlari +faststart ishlatadi. HEVC MP4 uchun hvc1 sample-entry tag beriladi. Barcha presetlar Rec.709 color primaries/transfer/matrix va limited range (tv) talab qiladi.

CRF qiymatlari boshlang‘ich siyosat, empirik kalibrlangan sifat kafolati emas. Ular haqiqiy material va montajchi bahosidan keyin qayta sozlanishi mumkin.

## 3. Creative profile bilan bog‘lanish

- Render target profile’dan width, height, fps numerator/denominator oladi.
- FPS rational qiymat sifatida saqlanadi; float faqat taqqoslashda ishlatiladi.
- fit_pad default: source aspect saqlanadi, kerak bo‘lsa canvas qora maydon bilan to‘ldiriladi.
- fill_crop: canvas to‘ldiriladi, chetlar kesilishi mumkin. Bu foydalanuvchi tanlashi kerak bo‘lgan framing qarori.
- Joriy presetlar chroma subsampling sababli juft width/height talab qiladi.

## 4. Render QC darvozalari

validate_render_probe() quyidagilarni tekshiradi:
1. Container va video codec presetga mosligi.
2. Profile width/height va rational FPS.
3. Pixel format va Rec.709 color metadata.
4. Kutilgan davomiylikdan og‘ish default ±0.5 sekunddan oshmasligi.
5. Frame count kutilgan qiymatdan ±1 frame ichida bo‘lishi.
6. Audio talab qilinganda audio stream, codec, 48 kHz sample rate va stereo channel soni.

QC natijasi passed va machine-readable issue code’lar bilan qaytadi.

## 5. Kod

- src/wedding_editor/render/presets.py
- src/wedding_editor/render/__init__.py
- src/wedding_editor/gui_media.py (A12 preview integration)
- tests/unit/test_render_presets.py
- tests/unit/test_gui_preview_coverage_paths.py

Preset moduli preset validatsiyasi, profile-derived target, aspect filter, FFmpeg output-side argument builder va FFprobe metadata QC kontraktini beradi. gui_media single-clip preview uchun h264_preview presetini ishlatadi va natijani umumiy QC validatoridan o‘tkazadi. Testlarda FFmpeg runner mock qilingan; haqiqiy render bajarilmagan.

## 6. Hali bajarilmagan ishlar

- V3 timeline’ni FFmpeg filter/concat graph’ga aylantiradigan timeline renderer yo‘q.
- Audio mixing, ducking, loudness/true-peak normalization va subtitle burn-in yo‘q.
- Hardware acceleration siyosati va CPU/GPU fallback yo‘q.
- Render queue, progress, cancel, retry/resume yo‘q.
- Render natijasini vizual/perceptual tekshirish yo‘q; QC hozircha faqat metadata darajasida.
- Preview UI hozircha preset tanlash menyusini bermaydi; u h264_preview presetini default ishlatadi. Delivery/master presetlarini timeline renderer’ga ulash keyingi ish.

## 7. Test dalillari

- tests/unit/test_render_presets.py: 16 passed; tests/unit/test_gui_preview_coverage_paths.py: 6 passed.
- ruff check src tests backend: PASS.
- mypy src backend: 61 source files, no issues.
- Full suite: 742 passed; Tcl/Tk muhiti talab qiladigan tests/unit/test_gui_window.py bu run’da exclude qilingan.
- Haqiqiy media, Premiere project yoki render jarayoni ishlatilmadi.
