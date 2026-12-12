---
description: AI Core Phase 1 uchun faqat o'qish rejimidagi arxitektura auditi
agent: plan
---

KARIMOV PRODUCTION AI EDITOR loyihasida AI Core Phase 1 dizaynini read-only audit qil.

Avval quyidagilarni o'qi:
- AGENTS.md
- .agents/rules/SAFETY.md
- docs/ai-core-roadmap-v1.md
- docs/ai-core-phase1-design.md
- docs/OPEN_CODE_TECHNICAL_AUDIT.md

So'ng mavjud kodni tekshir:
- src/wedding_editor/automation.py
- src/wedding_editor/core/models.py
- src/wedding_editor/core/creative_profiles.py
- src/wedding_editor/core/policy.py
- src/wedding_editor/core/safe_io.py
- src/wedding_editor/core/manifest.py
- src/wedding_editor/core/ingest.py
- src/wedding_editor/analysis/runner.py
- src/wedding_editor/analysis/sync_runner.py
- src/wedding_editor/analysis/edit_decisions.py
- src/wedding_editor/analysis/edl_builder.py

Majburiy cheklovlar:
- Hech qanday fayl yaratma, tahrirlama, o'chirma yoki ko'chirma.
- Test, render, Premiere yoki Media Encoder jarayonini ishga tushirma.
- Asl media, tashqi disklar, .prproj va credentials fayllarini ochma.
- Git mavjud deb taxmin qilma.
- Faqat kod va hujjatlarni o'qib xulosa chiqar.

Natijani o'zbek tilida quyidagi tuzilishda ber:
1. Hozir mavjud va test bilan tasdiqlangan imkoniyatlar.
2. Yetishmayotgan Phase 1 komponentlari.
3. Tavsiya etilgan orchestration package va kontraktlar.
4. Modul dependency grafigi va bajarilish ketma-ketligi.
5. Mavjud pipeline bilan backwards compatibility rejasi.
6. Source integrity, no-clobber, checkpoint va recovery xavflari.
7. Synthetic testlar ro'yxati va acceptance criteria.
8. Faylma-fayl kichik implementatsiya rejasi.
9. Har bir da'vo uchun kod fayli/satr yoki test dalili.
10. NOT VERIFIED deb qolishi kerak bo'lgan bandlar.

Audit oxirida kodga tegmasdan kut.
