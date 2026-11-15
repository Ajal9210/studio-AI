"""Ilova xatoliklari (exception ierarxiyasi).

Barcha xatolar bitta ildizdan meros oladi — shu tufayli CLI ham, GUI ham
xatoni bir xil usulda ushlab, foydalanuvchiga tushunarli xabar bera oladi.
"""

from __future__ import annotations

__all__ = [
    "AccessDeniedError",
    "AuditIntegrityError",
    "ConfigError",
    "MediaError",
    "PlanError",
    "SourceIntegrityError",
    "SyncError",
    "ToolIntegrityError",
    "WeddingEditorError",
    "WriteDeniedError",
    "XmlExportError",
]


class WeddingEditorError(Exception):
    """Ilovadagi barcha kutilgan xatolarning ildizi."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        if self.hint:
            return f"{self.message}\nMaslahat: {self.hint}"
        return self.message


class AccessDeniedError(WeddingEditorError):
    """Ruxsat etilmagan yo'lga kirish urinishi (manba himoyasi)."""


class WriteDeniedError(AccessDeniedError):
    """Yozish taqiqlangan joyga yozishga urinish (safe_io himoyasi)."""


class ToolIntegrityError(WriteDeniedError):
    """Pinned tashqi dastur (ffmpeg/ffprobe) butunligi buzilgan yoki e'lon qilinmagan.

    ``WriteDeniedError`` dan meros oladi: pinned binar ustidan har qanday
    o'zgartirish/yozish urinishi ham shu turkumga kiradi (fail-closed).
    """


class SourceIntegrityError(WeddingEditorError):
    """Manba fayllar o'zgargan — SHA-256 manifest mos kelmadi."""


class AuditIntegrityError(WeddingEditorError):
    """Audit log zanjiri buzilgan (satr o'chirilgan, tahrirlangan yoki tartibi buzilgan)."""


class MediaError(WeddingEditorError):
    """Media faylni o'qish/probe qilishda xato."""


class SyncError(WeddingEditorError):
    """Kameralar orasida sinxronizatsiya topilmadi yoki ishonchsiz."""


class PlanError(WeddingEditorError):
    """Montaj rejasini (EDL) qurishda mantiqiy xato."""


class XmlExportError(WeddingEditorError):
    """Premiere XML eksportida xato."""


class ConfigError(WeddingEditorError):
    """Konfiguratsiya fayli noto'g'ri yoki topilmadi."""
