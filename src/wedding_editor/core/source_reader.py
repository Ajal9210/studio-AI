"""Manba o'qish qatlami — faqat tekshirilgan fayllar ochiladi.

Bu modul ``"rb"`` dan boshqa rejimda fayl ochmaydi. Har bir ochishdan oldin
faylning SHA-256'si ma'lum bo'lsa (manifest berilgan bo'lsa) solishtiriladi.

Ikki darajali tekshiruv:

1. **Ochishdan oldin** — ``stat`` o'zgarmagan bo'lsa keshlangan hash ishlatiladi,
   aks holda qayta hashlanadi va manifest bilan solishtiriladi.
2. **Ochgandan keyin** — ``os.fstat`` bilan hajm/mtime yana tekshiriladi.
   Bu hash va ochish orasidagi poyga (race) oynasini yopadi.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import BinaryIO

from .errors import AccessDeniedError, SourceIntegrityError
from .paths import normalize_path
from .policy import PathRole, ProtectionPolicy
from .safe_io import FileDigest, SourceManifest

__all__ = ["SourceReader"]


class SourceReader:
    """Siyosat bilan chegaralangan, tekshiruvchi o'quvchi.

    Parameters
    ----------
    policy:
        Ruxsat etilgan manba ildizlari.
    manifest:
        Kutilgan hash'lar. Berilsa, mos kelmagan fayl **ochilmaydi**.
    """

    def __init__(
        self,
        policy: ProtectionPolicy,
        *,
        manifest: SourceManifest | None = None,
    ) -> None:
        self._policy = policy
        self._expected: dict[Path, FileDigest] = (
            {normalize_path(entry.path): entry for entry in manifest.entries.values()}
            if manifest is not None
            else {}
        )

    def refresh(self) -> None:
        """Keshni tozalaydi — keyingi tekshiruv qayta hashlaydi."""
        # Integrity checks are deliberately uncached.
        return None

    def _digest_handle(self, target: Path, handle: BinaryIO) -> FileDigest:
        """Hash the exact open handle and reject metadata changes during hashing."""
        before = os.fstat(handle.fileno())
        handle.seek(0)
        digest = hashlib.sha256()
        total = 0
        while block := handle.read(1024 * 1024):
            digest.update(block)
            total += len(block)
        after = os.fstat(handle.fileno())
        if (
            before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or total != after.st_size
        ):
            raise SourceIntegrityError(
                f"Fayl hash hisoblanayotganda o'zgardi: {target}",
                hint="O'qish to'xtatildi. Manba faylini tekshirib, qaytadan boshlang.",
            )
        return FileDigest(
            path=str(target),
            size=after.st_size,
            mtime_ns=after.st_mtime_ns,
            sha256=digest.hexdigest(),
        )

    def _assert_expected(self, target: Path, digest: FileDigest) -> None:
        expected = self._expected.get(target)
        if expected is not None and expected.sha256 != digest.sha256:
            raise SourceIntegrityError(
                f"Manba fayli manifestga mos kelmaydi: {target}",
                hint="Fayl tashqi dastur tomonidan o'zgartirilgan. Ishni to'xtatib, tekshiring.",
            )

    def check(self, path: Path | str, *, force: bool = False) -> FileDigest:
        """Har chaqiruvda faylni yangidan SHA-256 bilan tekshiradi."""
        target = normalize_path(path)
        if self._policy.role_of(target) is not PathRole.SOURCE:
            raise AccessDeniedError(
                f"Faqat manba faylini tekshirish mumkin: {path}",
                hint="Natija (output) fayllari manifestga kirmaydi.",
            )
        with target.open("rb") as handle:
            digest = self._digest_handle(target, handle)
        self._assert_expected(target, digest)
        return digest

    def open_binary(self, path: Path | str) -> BinaryIO:
        """Hash va o'qishni bitta ochilgan read-only handle orqali bajaradi."""
        target = normalize_path(path)
        if self._policy.role_of(target) is not PathRole.SOURCE:
            raise AccessDeniedError(
                f"Faqat manba faylini ochish mumkin: {path}",
                hint="Natija (output) fayllari manba sifatida ochilmaydi.",
            )
        handle = target.open("rb")
        try:
            digest = self._digest_handle(target, handle)
            self._assert_expected(target, digest)
            handle.seek(0)
        except BaseException:
            handle.close()
            raise
        return handle

    def read_bytes(self, path: Path | str) -> bytes:
        """Kichik faylni to'liq o'qiydi (tekshiruvdan keyin)."""
        with self.open_binary(path) as handle:
            return handle.read()
