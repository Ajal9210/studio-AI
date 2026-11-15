"""Xavfsiz fayl tizimi qatlami (Safe I/O).

Bu modul — ilovadagi **yagona yozish nuqtasi**. Buzilmas qoidalar:

1. Barcha yozishlar :class:`SafeWriter` orqali bajariladi.
2. Yozish faqat ruxsat etilgan ``output_root`` ichida mumkin.
3. Manba media fayllar **faqat** ``"rb"`` rejimida ochiladi.
4. Bu modulda ``delete`` / ``rename`` / ``move`` imkoniyati **ataylab yo'q** —
   chaqirilsa :class:`NotImplementedError` ko'tariladi.
5. Mavjud fayl ustidan yozish taqiqlangan (``overwrite=False`` standart).
6. Har bir yozishdan oldin SHA-256 manifest olinadi va keyin tekshiriladi.

Vaqt birligi bilan adashtirmaslik kerak: bu modul faqat fayllar bilan ishlaydi.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final, Literal

from .errors import SourceIntegrityError, WriteDeniedError
from .paths import normalize_path, validate_relative

__all__ = [
    "FileDigest",
    "ManifestDiff",
    "SafeWriter",
    "SourceManifest",
    "WriteRecord",
    "digest_file",
    "sha256_file",
]

_READ_CHUNK: Final = 1024 * 1024
_TEMP_PREFIX: Final = ".we-tmp-"
_MANIFEST_SCHEMA: Final = "source-manifest/1"


def _publish_no_clobber(tmp_path: Path, target: Path) -> None:
    """Temp faylni nishonga **ustidan yozmasdan** joylashtiradi.

    ``os.replace`` dan farqli o'laroq, nishon paydo bo'lib qolsa (race) xato
    ko'taradi — shuning uchun "ustidan yozish taqiqlangan" qoidasi atomar.
    """
    if os.name == "nt":
        # Windows'da ``os.rename`` nishon mavjud bo'lsa FileExistsError beradi.
        os.rename(tmp_path, target)
        return
    # POSIX'da ``os.link`` atomar va mavjud faylni bosmaydi.
    os.link(tmp_path, target)
    tmp_path.unlink()


def sha256_file(path: Path, *, chunk_size: int = _READ_CHUNK) -> str:
    """Faylning SHA-256 xeshini hisoblaydi. Fayl **faqat o'qish** uchun ochiladi."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while block := handle.read(chunk_size):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class FileDigest:
    """Bitta manba faylning qayd etilgan holati."""

    path: str
    size: int
    mtime_ns: int
    sha256: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "size": self.size,
            "mtime_ns": self.mtime_ns,
            "sha256": self.sha256,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> FileDigest:
        return cls(
            path=str(data["path"]),
            size=int(data["size"]),
            mtime_ns=int(data["mtime_ns"]),
            sha256=str(data["sha256"]),
        )


def digest_file(path: Path) -> FileDigest:
    """Faylning hajmi, mtime va SHA-256 sini oladi (o'zgartirmaydi)."""
    resolved = Path(path)
    stat = resolved.stat()
    return FileDigest(
        path=str(resolved),
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        sha256=sha256_file(resolved),
    )


@dataclass(frozen=True, slots=True)
class ManifestDiff:
    """Ikki manifest orasidagi farq."""

    added: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()
    modified: tuple[str, ...] = ()

    @property
    def is_clean(self) -> bool:
        """Farq yo'qmi?"""
        return not (self.added or self.removed or self.modified)

    def describe(self) -> str:
        if self.is_clean:
            return "Manba o'zgarmadi"
        parts = []
        if self.added:
            parts.append(f"qo'shildi={len(self.added)}")
        if self.removed:
            parts.append(f"o'chirildi={len(self.removed)}")
        if self.modified:
            parts.append(f"o'zgardi={len(self.modified)}")
        return "Manba o'zgargan: " + ", ".join(parts)


@dataclass(frozen=True, slots=True)
class WriteRecord:
    """``dry_run`` rejimida rejalashtirilgan yozuv."""

    kind: Literal["mkdir", "write"]
    path: str
    bytes: int = 0


@dataclass(slots=True)
class SourceManifest:
    """Manba fayllar to'plamining SHA-256 manifesti."""

    _entries: dict[str, FileDigest] = field(default_factory=dict)

    @classmethod
    def build(cls, paths: Iterable[Path]) -> SourceManifest:
        entries: dict[str, FileDigest] = {}
        for path in paths:
            digest = digest_file(path)
            entries[digest.path] = digest
        return cls(entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    @property
    def entries(self) -> Mapping[str, FileDigest]:
        return dict(self._entries)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": _MANIFEST_SCHEMA,
            "count": len(self._entries),
            "entries": [e.as_dict() for e in sorted(self._entries.values(), key=lambda i: i.path)],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SourceManifest:
        schema = data.get("schema")
        if schema != _MANIFEST_SCHEMA:
            raise SourceIntegrityError(
                f"Manifest sxemasi noto'g'ri: {schema!r} (kutilgan {_MANIFEST_SCHEMA!r})"
            )
        raw = data.get("entries", [])
        return cls({str(item["path"]): FileDigest.from_dict(item) for item in raw})

    def diff(self, other: SourceManifest) -> ManifestDiff:
        before = self._entries
        after = other._entries
        return ManifestDiff(
            added=tuple(sorted(set(after) - set(before))),
            removed=tuple(sorted(set(before) - set(after))),
            modified=tuple(
                sorted(k for k in set(before) & set(after) if before[k].sha256 != after[k].sha256)
            ),
        )

    def assert_unchanged(self, other: SourceManifest) -> None:
        """Manba o'zgargan bo'lsa :class:`SourceIntegrityError` ko'taradi."""
        diff = self.diff(other)
        if not diff.is_clean:
            raise SourceIntegrityError(
                diff.describe(),
                hint="Manba fayllar tashqi dastur tomonidan o'zgartirilgan bo'lishi mumkin. "
                "Ishni qaytadan boshlang.",
            )


class SafeWriter:
    """Ruxsat etilgan ildiz ichida xavfsiz yozuvchi.

    Parameters
    ----------
    root:
        Yagona yozish ildizi (masalan ``Output/WEDDING_...``). Bu papka
        avtomatik yaratilmaydi — chaqiruvchi ``ensure_dir`` bilan yaratadi.
    dry_run:
        ``True`` bo'lsa hech narsa yozilmaydi; faqat :attr:`records` to'ldiriladi.
    """

    def __init__(self, root: Path | str, *, dry_run: bool = False) -> None:
        self._root = normalize_path(Path(root))
        self._dry_run = dry_run
        self._records: list[WriteRecord] = []

    @property
    def root(self) -> Path:
        return self._root

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    @property
    def records(self) -> tuple[WriteRecord, ...]:
        return tuple(self._records)

    # ------------------------------------------------------------------ resolve
    def _resolve(self, relative: str | Path) -> Path:
        """Nisbiy yo'lni ildiz ichidagi mutlaq yo'lga aylantiradi.

        Mutlaq yo'l, ``..``, NTFS oqimi (``:``), qurilma nomi, oxiridagi
        nuqta/bo'shliq yoki ildizdan chiqadigan har qanday yo'l rad etiladi.
        """
        parts = validate_relative(relative)
        candidate = normalize_path(self._root.joinpath(*parts))
        if candidate == self._root:
            raise WriteDeniedError("Ildiz papkaning o'zini fayl sifatida yozib bo'lmaydi.")
        if not candidate.is_relative_to(self._root):
            raise WriteDeniedError(
                f"Yo'l ruxsat etilgan ildizdan tashqarida: {relative!r}",
                hint=f"Ruxsat etilgan ildiz: {self._root}",
            )
        return candidate

    def _assert_still_contained(self, target: Path) -> None:
        """Yozishdan oldin yo'lni qayta tekshiradi (junction TOCTOU himoyasi).

        Tekshiruvdan keyin papka junction/symlink'ga almashtirilishi mumkin —
        shuning uchun haqiqiy nishon yana bir marta ildiz bilan solishtiriladi.
        """
        resolved = normalize_path(target)
        if not resolved.is_relative_to(self._root):
            raise WriteDeniedError(
                f"Yo'l yozish paytida ildizdan tashqariga chiqdi: {target}",
                hint=f"Ruxsat etilgan ildiz: {self._root}",
            )

    # ------------------------------------------------------------------ helpers
    def path(self, relative: str | Path) -> Path:
        """Yo'lni validatsiya qilib qaytaradi (yozmaydi)."""
        return self._resolve(relative)

    def exists(self, relative: str | Path) -> bool:
        return self._resolve(relative).exists()

    def ensure_dir(self, relative: str | Path) -> Path:
        """Papka yaratadi (mavjud bo'lsa xato bermaydi)."""
        target = self._resolve(relative)
        if self._dry_run:
            self._records.append(WriteRecord(kind="mkdir", path=str(target)))
            return target
        target.mkdir(parents=True, exist_ok=True)
        self._assert_still_contained(target)
        return target

    def ensure_root(self, *, fresh: bool = False) -> Path:
        """Ildiz papkani yaratadi.

        ``fresh=True`` bo'lsa papka allaqachon mavjud bo'lsa ``FileExistsError``
        ko'tariladi — bu yangi run papkasini atomar "egallash" uchun kerak.
        """
        if self._dry_run:
            self._records.append(WriteRecord(kind="mkdir", path=str(self._root)))
            return self._root
        self._root.mkdir(parents=True, exist_ok=not fresh)
        self._assert_still_contained(self._root)
        return self._root

    # ------------------------------------------------------------------ writes
    def write_bytes(
        self,
        relative: str | Path,
        data: bytes,
        *,
        overwrite: bool = False,
    ) -> Path:
        """Baytlarni atomar yozadi (temp fayl + ``os.replace``)."""
        target = self._resolve(relative)
        if self._dry_run:
            self._records.append(WriteRecord(kind="write", path=str(target), bytes=len(data)))
            return target
        if target.exists() and not overwrite:
            raise WriteDeniedError(
                f"Fayl allaqachon mavjud: {target}",
                hint="Ustidan yozish taqiqlangan. Yangi timestamped papka ishlating.",
            )

        target.parent.mkdir(parents=True, exist_ok=True)
        self._assert_still_contained(target)
        fd, tmp_name = tempfile.mkstemp(prefix=_TEMP_PREFIX, dir=target.parent)
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            self._assert_still_contained(target)
            if overwrite:
                os.replace(tmp_path, target)
            else:
                try:
                    _publish_no_clobber(tmp_path, target)
                except FileExistsError as exc:
                    raise WriteDeniedError(
                        f"Fayl allaqachon mavjud: {target}",
                        hint="Ustidan yozish taqiqlangan. Yangi timestamped papka ishlating.",
                    ) from exc
        except BaseException:
            # Faqat shu chaqiruv yaratgan temp faylni tozalaymiz — boshqa hech narsa.
            tmp_path.unlink(missing_ok=True)
            raise
        return target

    def write_text(
        self,
        relative: str | Path,
        text: str,
        *,
        encoding: str = "utf-8",
        overwrite: bool = False,
    ) -> Path:
        return self.write_bytes(relative, text.encode(encoding), overwrite=overwrite)

    def write_json(
        self,
        relative: str | Path,
        payload: Any,
        *,
        overwrite: bool = False,
    ) -> Path:
        """JSON yozadi. ``ensure_ascii=False`` — kirill/o'zbek belgilari saqlanadi."""
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        return self.write_text(relative, text, overwrite=overwrite)

    def append_line(
        self,
        relative: str | Path,
        line: str,
        *,
        encoding: str = "utf-8",
    ) -> Path:
        """Mavjud faylga **faqat qo'shadi** — hech qachon truncate qilmaydi.

        Bu audit log uchun kerak: eski yozuvlar o'zgartirilmasligi shart.
        Fayl ``O_APPEND`` bilan ochiladi, shuning uchun yozuv satr darajasida
        atomar bo'ladi.
        """
        body = line.rstrip("\r\n")
        if "\n" in body or "\r" in body:
            raise WriteDeniedError(
                "Bir chaqiruvda faqat bitta satr qo'shish mumkin (ichida newline bor).",
            )
        target = self._resolve(relative)
        data = (body + "\n").encode(encoding)
        if self._dry_run:
            self._records.append(WriteRecord(kind="write", path=str(target), bytes=len(data)))
            return target

        target.parent.mkdir(parents=True, exist_ok=True)
        self._assert_still_contained(target)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0)
        fd = os.open(target, flags, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        return target

    # --------------------------------------------------------- forbidden ops
    def delete(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError(
            "O'chirish (delete) bu ilovada taqiqlangan. Manba va natijalar himoyalangan."
        )

    def rename(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError("Qayta nomlash (rename) bu ilovada taqiqlangan.")

    def move(self, *args: Any, **kwargs: Any) -> None:
        raise NotImplementedError("Ko'chirish (move) bu ilovada taqiqlangan.")
