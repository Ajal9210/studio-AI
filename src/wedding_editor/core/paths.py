"""Yo'l xavfsizligi — Windows'ga xos tuzoqlarga qarshi qat'iy validatsiya.

Bu modul **hech narsa yozmaydi**. Faqat yo'lni tekshiradi va normallashtiradi.
Shu tufayli uni ``safe_io``, ``policy`` va konfiguratsiya birgalikda ishlatadi —
himoya qoidasi bitta joyda turadi.

Nega alohida modul? Chunki Windows'da "oddiy" yo'l tekshiruvi yetarli emas:

* ``x.txt:evil`` — NTFS Alternate Data Stream; ``exists()`` ``False`` qaytaradi,
  lekin yozuv mavjud faylning ichiga tushadi.
* ``x.txt.`` / ``x.txt `` — Win32 buni ``x.txt`` deb normallashtiradi.
* ``CON``, ``NUL``, ``COM1`` — fayl emas, qurilma.
* ``\\\\?\\`` va ``\\\\server\\share`` — normallashtirishni chetlab o'tadi.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

from .errors import WriteDeniedError

__all__ = [
    "RESERVED_DEVICE_NAMES",
    "is_drive_root",
    "normalize_path",
    "overlaps",
    "validate_relative",
]

# Windows qurilma nomlari. Kengaytma bo'lsa ham qurilma bo'lib qoladi (``CON.txt``).
RESERVED_DEVICE_NAMES: Final[frozenset[str]] = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

# NTFS'da fayl nomida bo'lishi mumkin bo'lmagan belgilar (``:`` alohida tekshiriladi).
_INVALID_CHARS: Final[frozenset[str]] = frozenset('<>"|?*')

_MAX_PART_LEN: Final = 255


def normalize_path(path: Path | str) -> Path:
    """Mutlaq, normallashtirilgan va case-folded yo'l.

    ``realpath`` junction/symlink'larni ham ochadi — shuning uchun containment
    tekshiruvi haqiqiy nishonga qarab bajariladi.
    """
    return Path(os.path.normcase(os.path.realpath(os.fspath(path))))


def is_drive_root(path: Path) -> bool:
    """Yo'l disk ildizimi (``D:\\``)?"""
    resolved = normalize_path(path)
    return resolved.parent == resolved


def overlaps(first: Path, second: Path) -> bool:
    """Yo'llar bir xilmi yoki biri ikkinchisining ichidami (ikki tomonlama)?"""
    a = normalize_path(first)
    b = normalize_path(second)
    return a == b or a.is_relative_to(b) or b.is_relative_to(a)


def validate_relative(relative: str | Path) -> tuple[str, ...]:
    """Yozish uchun nisbiy yo'lni tekshiradi va qismlarga ajratadi.

    Raises
    ------
    WriteDeniedError
        Yo'l mutlaq bo'lsa, ``..`` bo'lsa, ADS/qurilma nomi/control char/
        noto'g'ri belgi bo'lsa yoki oxirida nuqta/bo'shliq bo'lsa.
    """
    # Treat Windows separators consistently even when validating on POSIX.
    # This rejects UNC/root-relative paths and traversal in either separator style.
    rel = Path(str(relative).replace("\\\\", "/"))

    # ``\`` yoki ``\foo`` — drive'siz root-relative yo'l. ``is_absolute()`` buni
    # ushlamaydi (Windows'da drive bo'lmasa False), lekin ``joinpath`` ildizni
    # tashlab yuboradi va yo'l disk ildiziga "sakraydi".
    if rel.root or rel.drive or rel.is_absolute():
        raise WriteDeniedError(
            f"Mutlaq yo'l bilan yozish taqiqlangan: {relative!r}",
            hint="Faqat output ildiziga nisbatan yo'l bering.",
        )

    parts = rel.parts
    if not parts:
        raise WriteDeniedError(
            f"Bo'sh yo'l bilan yozib bo'lmaydi: {relative!r}",
            hint="Kamida bitta fayl nomi bering.",
        )

    for part in parts:
        _validate_part(part, relative)

    return parts


def _validate_part(part: str, original: str | Path) -> None:
    """Bitta yo'l qismini tekshiradi."""
    if part in {"", ".", ".."}:
        raise WriteDeniedError(
            f"Yo'lda '..' yoki bo'sh qism bor: {original!r}",
            hint="Ildizdan chiqadigan yo'l taqiqlangan.",
        )

    # ADS: ``fayl.txt:stream`` — exists() False, lekin yozuv mavjud faylga tushadi.
    if ":" in part:
        raise WriteDeniedError(
            f"NTFS oqimi (':' belgisi) taqiqlangan: {original!r}",
            hint="Alternate Data Stream orqali mavjud faylni o'zgartirib bo'lmaydi.",
        )

    if part != part.rstrip(" ."):
        raise WriteDeniedError(
            f"Nom oxirida nuqta yoki bo'shliq bo'lishi mumkin emas: {original!r}",
            hint="Win32 bunday nomni boshqa faylga normallashtiradi.",
        )

    if any(ord(char) < 32 or ord(char) == 127 for char in part):
        raise WriteDeniedError(
            f"Nomda boshqaruv belgisi bor: {original!r}",
        )

    invalid = sorted(set(part) & _INVALID_CHARS)
    if invalid:
        raise WriteDeniedError(
            f"Nomda Windows uchun noto'g'ri belgi bor: {''.join(invalid)!r} ({original!r})",
        )

    # ``CON``, ``con.txt``, ``a/CON/b`` — barchasi qurilma.
    stem = part.split(".", 1)[0].strip().upper()
    if stem in RESERVED_DEVICE_NAMES:
        raise WriteDeniedError(
            f"Zaxiralangan qurilma nomi ishlatilgan: {part!r}",
            hint="CON, PRN, AUX, NUL, COM1-9, LPT1-9 — fayl nomi emas.",
        )

    if len(part) > _MAX_PART_LEN:
        raise WriteDeniedError(
            f"Nom juda uzun ({len(part)} belgi, maksimum {_MAX_PART_LEN}): {original!r}",
        )
