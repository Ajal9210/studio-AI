STUDIO AI 1.0 — KARIMOV PRODUCTION EKOTIZIMI
=============================================

Bu papka Studio AI 1.0 mahsulotining yagona va to'liq ishchi kod bazasidir
(Desktop + Premiere CEP + AI Core + Licensing + Cloud API + Next.js Web + Installer).

ASOSIY MODULLAR:
1. AI Core va 8 ta montaj profili (`configs/creative_profiles.yaml`, `src/wedding_editor/`):
   - AI Wedding, AI Commercial, AI Product, AI Social Media,
     AI Automotive, AI Motion Design, AI Events, AI Custom
   - Media Analyzer, Scene Intelligence, Audio/Sync Engine, Motion Engine,
     Text Engine (UZ/RU/EN), QC Inspector, Hybrid Creative Memory, Adaptive ModelRouter
   - Edit Preservation Engine (`SequenceSnapshot` orqali qo'lda tahrirlarni saqlash)
2. Premiere Pro integratsiyasi (`premiere-extension/`, `premiere_bridge.py`):
   - Doimiy saqlanadigan pairing token, port moslashuvi va Sequence Snapshot olish
   - Windows CEP o'rnatuvchisi: `installer/install_cep_panel.ps1`
3. Litsenziya va Obuna (`licensing/`, `backend/licensing/`):
   - 3 kunlik trial, 3..12 funksiya sloti, $19 yillik tarif, AI kreditlari carry-over
   - Ed25519 imzolangan tokenlar va atomik Updater Manager + rollback
4. Studio AI Cloud (`cloud/` + PostgreSQL):
   - FastAPI + SQLAlchemy 2.0 (`cloud/app/main.py`, `cloud/sql/001_initial.sql`)
   - Google OAuth2, email/parol tiklash, billing webhook, Owner/Staff RBAC
5. Studio AI Web (`web/`):
   - 12 ta Next.js sahifasi: Home, Products, Pricing, Auth, Cabinet, Licenses,
     Devices, Downloads, Support, AI Workspace, Owner Admin, Staff Admin

ISHGA TUSHIRISH VA TEKSHIRISH:
- Windows Desktop: `SETUP_AND_RUN.bat` va sifat darvozasi uchun `DEV_CHECKS.cmd`
- CEP Panel (Premiere Pro): `powershell -File installer\install_cep_panel.ps1`
- Windows Installer (.exe): `powershell -File installer\build_release.ps1`
- Cloud + PostgreSQL + Web: `docker compose up --build`
- Sintetik E2E tekshiruv: `python tools/synthetic_e2e_verify.py`
