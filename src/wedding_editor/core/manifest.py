"""SHA-256 manifest hayot sikli.

Sikl uch bosqichdan iborat:

``begin``
    Run boshida barcha manba fayllar hashlanadi va ``manifest.begin.json``
    yoziladi. Bu — **baseline**; keyin hech qachon o'zgartirilmaydi.
``checkpoint``
    Oraliq tekshiruv: avval arzon ``stat`` (hajm + mtime), farq bo'lsa to'liq
    qayta hash. O'zgarish topilsa — ish **to'xtatiladi**.
``end``
    Yakuniy to'liq hash. ``manifest.end.json`` va ``manifest.diff.json``
    yoziladi, so'ng farq bo'lsa ``SourceIntegrityError`` ko'tariladi.

Muhim: dalil **avval yoziladi, keyin xato ko'tariladi** — shuning uchun
muvaffaqiyatsiz run ham tekshiriladigan iz qoldiradi.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Final

from .errors import AccessDeniedError, ConfigError, SourceIntegrityError
from .policy import PathRole, ProtectionPolicy
from .safe_io import ManifestDiff, SafeWriter, SourceManifest

__all__ = [
    "ManifestSession",
    "latest_run_dir",
    "load_manifest",
    "new_run_dir",
    "verify_run",
]

_BEGIN: Final = "manifest.begin.json"
_END: Final = "manifest.end.json"
_DIFF: Final = "manifest.diff.json"


def new_run_dir(output_root: Path, *, now: datetime | None = None) -> Path:
    """Yangi timestamped run papkasi yo'lini tanlaydi (yaratmaydi).

    Bir sekundda bir nechta run bo'lsa ``-2``, ``-3`` qo'shiladi.
    """
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    candidate = output_root / f"run-{stamp}"
    index = 1
    while candidate.exists():
        index += 1
        candidate = output_root / f"run-{stamp}-{index}"
    return candidate


def latest_run_dir(output_root: Path) -> Path | None:
    """Eng yangi ``run-*`` papkasini qaytaradi (bo'lmasa ``None``)."""
    if not output_root.is_dir():
        return None
    runs = [
        path for path in output_root.iterdir() if path.is_dir() and path.name.startswith("run-")
    ]
    if not runs:
        return None
    return max(runs, key=lambda path: (path.stat().st_mtime_ns, path.name))


def load_manifest(path: Path) -> SourceManifest:
    """Manifest faylini o'qiydi (faqat o'qish)."""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Manifest faylini o'qib bo'lmadi: {path}", hint=str(exc)) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SourceIntegrityError(f"Manifest JSON buzilgan: {path}", hint=str(exc)) from exc
    return SourceManifest.from_dict(data)


def verify_run(run_dir: Path) -> ManifestDiff:
    """Run boshidagi manifestni hozirgi manba bilan solishtiradi.

    Faqat manifestda qayd etilgan fayllar tekshiriladi. Agar fayl o'chirilgan
    bo'lsa, u ``removed`` ro'yxatiga tushadi (hashlash urinilmaydi).
    """
    manifest = load_manifest(run_dir / _BEGIN)
    existing = [
        Path(entry.path) for entry in manifest.entries.values() if Path(entry.path).is_file()
    ]
    current = SourceManifest.build(existing)
    return manifest.diff(current)


@dataclass(slots=True)
class ManifestSession:
    """Bitta run uchun manifest sessiyasi.

    ``writer`` — output run papkasiga yozuvchi. Manba fayllari **hech qachon**
    yozilmaydi; sessiya faqat o'qiydi va output'ga dalil yozadi.
    """

    policy: ProtectionPolicy
    writer: SafeWriter
    paths: tuple[Path, ...]
    _begin: SourceManifest | None = field(default=None, init=False, repr=False)

    def begin(self) -> SourceManifest:
        """Baseline manifestni quradi va output'ga yozadi."""
        self._assert_source_paths()
        manifest = self._build()
        self.writer.write_json(_BEGIN, manifest.to_dict())
        self._begin = manifest
        return manifest

    def resume(self) -> SourceManifest:
        """Restore a persisted baseline only when every selected source is unchanged.

        A failed resume writes a separate diagnostic diff and leaves the original
        begin manifest and waiting checkpoint intact for inspection.
        """
        self._assert_source_paths()
        baseline = load_manifest(self.writer.path(_BEGIN))
        current = self._build()
        diff = baseline.diff(current)
        if not diff.is_clean:
            self.writer.write_json(
                "manifest.resume.diff.json",
                {
                    "clean": False,
                    "added": list(diff.added),
                    "removed": list(diff.removed),
                    "modified": list(diff.modified),
                },
            )
            raise SourceIntegrityError(
                diff.describe(),
                hint="Checkpoint'dan davom etish rad etildi: manba fayllari o'zgargan.",
            )
        self._begin = baseline
        return baseline

    def checkpoint(self) -> ManifestDiff:
        """Oraliq tekshiruv. O'zgarish bo'lsa ``SourceIntegrityError``."""
        before = self._require_begin()
        # Never use size/mtime as an integrity shortcut.
        diff = before.diff(self._build())
        if not diff.is_clean:
            raise SourceIntegrityError(
                diff.describe(),
                hint="Manba o'zgargan. Ish to'xtatildi — tekshirib, qaytadan boshlang.",
            )
        return diff

    def end(self) -> ManifestDiff:
        """Yakuniy tekshiruv: dalil yoziladi, keyin (agar farq bo'lsa) xato."""
        before = self._require_begin()
        after = self._build()
        diff = before.diff(after)
        self.writer.write_json(_END, after.to_dict())
        self.writer.write_json(
            _DIFF,
            {
                "clean": diff.is_clean,
                "added": list(diff.added),
                "removed": list(diff.removed),
                "modified": list(diff.modified),
            },
        )
        if not diff.is_clean:
            raise SourceIntegrityError(
                diff.describe(),
                hint="Manba o'zgargan — natija ishonchsiz. Tekshirib, qaytadan boshlang.",
            )
        return diff

    # ------------------------------------------------------------------ helpers
    def _assert_source_paths(self) -> None:
        for path in self.paths:
            if self.policy.role_of(path) is not PathRole.SOURCE:
                raise AccessDeniedError(
                    f"Manba bo'lmagan yo'l manifestga qo'shilmoqda: {path}",
                    hint="Faqat `source_roots` ichidagi fayllar hashlanadi.",
                )

    def _require_begin(self) -> SourceManifest:
        if self._begin is None:
            raise RuntimeError("Manifest sessiyasi boshlanmagan — avval begin() chaqiring.")
        return self._begin

    def _build(self) -> SourceManifest:
        try:
            return SourceManifest.build(self.paths)
        except OSError as exc:
            raise SourceIntegrityError(
                f"Manba faylini o'qib bo'lmadi: {exc.filename or exc}",
                hint="Fayl mavjudmi va o'qish huquqi bormi — tekshiring.",
            ) from exc
