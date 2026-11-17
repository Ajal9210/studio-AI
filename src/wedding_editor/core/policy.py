"""Himoya siyosati — manba va output rollarini qat'iy ajratish.

Bu modul ilovaning **birinchi darvozasi**. Ishga tushishda bir marta quriladi va
qurilmasa (yoki qoida buzilsa) ilova **umuman ishlamaydi** — fail-closed.

Rollar:

* ``SOURCE`` — to'y materiali. Faqat o'qish. Hech qachon yozilmaydi.
* ``OUTPUT`` — yangi natijalar. Faqat shu yerga yoziladi.
* ``TOOLS`` — pinned binarlar (ffmpeg/ffprobe). Faqat o'qish.

Eng muhim qoida: ``output`` va ``source`` **ikki tomonlama** kesishmasligi kerak.
Aks holda "output" deb atalgan papka aslida manbaning ichida bo'lib qoladi va
barcha himoya qog'ozda qoladi.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .errors import AccessDeniedError, ConfigError, WriteDeniedError
from .paths import is_drive_root, normalize_path, overlaps

__all__ = ["PathRole", "ProtectionPolicy", "build_policy"]

_POLICY_VERSION = 1


class PathRole(StrEnum):
    """Yo'lning roli."""

    SOURCE = "source"
    OUTPUT = "output"
    TOOLS = "tools"


@dataclass(frozen=True, slots=True)
class ProtectionPolicy:
    """Tekshirilgan, o'zgarmas rol xaritasi.

    To'g'ridan-to'g'ri konstruktor ham validatsiyadan o'tadi — ``build_policy``
    yagona yo'l emas, ya'ni himoyani chetlab o'tib bo'lmaydi.
    """

    sources: tuple[Path, ...]
    output_root: Path
    tools_dir: Path | None = None

    def __post_init__(self) -> None:
        # Takrorlarni olib tashlaymiz, lekin tartibni saqlaymiz.
        sources = tuple(dict.fromkeys(normalize_path(path) for path in self.sources))
        output = normalize_path(self.output_root)
        tools = normalize_path(self.tools_dir) if self.tools_dir is not None else None

        object.__setattr__(self, "sources", sources)
        object.__setattr__(self, "output_root", output)
        object.__setattr__(self, "tools_dir", tools)

        _validate_layout(output, sources, tools)

    def with_source_root(self, source_root: Path | str) -> ProtectionPolicy:
        """Return a policy that also protects one explicitly selected source folder.

        This lets first-run users choose their media folder without editing YAML.
        The normal layout validation still rejects output/source overlap.
        """
        selected = normalize_path(source_root)
        return ProtectionPolicy(
            sources=(*self.sources, selected),
            output_root=self.output_root,
            tools_dir=self.tools_dir,
        )

    @property
    def policy_id(self) -> str:
        """Siyosatning qisqa, barqaror identifikatori (audit log uchun)."""
        payload = {
            "version": _POLICY_VERSION,
            "sources": [path.as_posix() for path in self.sources],
            "output": self.output_root.as_posix(),
            "tools": self.tools_dir.as_posix() if self.tools_dir is not None else None,
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]

    def role_of(self, path: Path | str) -> PathRole | None:
        """Yo'l qaysi rolga tegishli? Hech biriga tegishli bo'lmasa ``None``."""
        target = normalize_path(path)

        # SOURCE eng yuqori prioritet: noto'g'ri sozlangan output ham manbani
        # hech qachon "yoziladigan" deb hisoblamaydi.
        for source in self.sources:
            if target == source or target.is_relative_to(source):
                return PathRole.SOURCE
        if self.tools_dir is not None and (
            target == self.tools_dir or target.is_relative_to(self.tools_dir)
        ):
            return PathRole.TOOLS
        if target == self.output_root or target.is_relative_to(self.output_root):
            return PathRole.OUTPUT
        return None

    def assert_readable(self, path: Path | str) -> None:
        """Yo'l ruxsat etilgan ildizlardan birida bo'lishi shart."""
        role = self.role_of(path)
        if role is None:
            raise AccessDeniedError(
                f"Yo'l hech bir ruxsat etilgan ildiz ichida emas: {path}",
                hint="Manba, output yoki tools papkasi ichidagi faylni bering.",
            )

    def assert_writable(self, path: Path | str) -> None:
        """Faqat OUTPUT ichiga yozish mumkin. Manba — hech qachon."""
        role = self.role_of(path)
        if role is PathRole.OUTPUT:
            return
        if role is PathRole.SOURCE:
            raise WriteDeniedError(
                f"Manba fayli faqat o'qish uchun: {path}",
                hint="Original material o'zgartirilmaydi. Natijani output papkasiga yozing.",
            )
        if role is PathRole.TOOLS:
            raise WriteDeniedError(
                f"Tools papkasi faqat o'qish uchun: {path}",
                hint="Pinned binarlarni o'zgartirish taqiqlangan.",
            )
        raise WriteDeniedError(
            f"Yo'l output ildizi ichida emas: {path}",
            hint=f"Ruxsat etilgan output: {self.output_root}",
        )


def build_policy(
    *,
    sources: Iterable[Path] = (),
    output_root: Path,
    tools_dir: Path | None = None,
) -> ProtectionPolicy:
    """Siyosatni quradi va qat'iy tekshiradi. Xato bo'lsa ``ConfigError``."""
    return ProtectionPolicy(
        sources=tuple(sources),
        output_root=output_root,
        tools_dir=tools_dir,
    )


def _validate_layout(
    output: Path,
    sources: tuple[Path, ...],
    tools: Path | None,
) -> None:
    _require_dir(output, "Output ildizi")
    if is_drive_root(output):
        raise ConfigError(
            f"Output ildizi disk ildizi bo'la olmaydi: {output}",
            hint="Masalan `D:\\Projects\\wedding-ai-editor\\Output` kabi aniq papka bering.",
        )

    for source in sources:
        _require_dir(source, "Manba ildizi")
        if is_drive_root(source):
            raise ConfigError(
                f"Manba ildizi disk ildizi bo'la olmaydi: {source}",
                hint="Butun diskni manba deb belgilash xavfli — aniq papka bering.",
            )
        if overlaps(source, output):
            raise ConfigError(
                f"Manba va output kesishadi: {source} <-> {output}",
                hint="Output manbaning ichida ham, tashqarisida ham bo'lishi mumkin emas.",
            )

    if tools is not None:
        _require_dir(tools, "Tools papkasi")
        if overlaps(tools, output):
            raise ConfigError(
                f"Tools va output kesishadi: {tools} <-> {output}",
                hint="Binarlar va natijalar alohida papkalarda turishi kerak.",
            )


def _require_dir(path: Path, label: str) -> None:
    if not path.exists():
        raise ConfigError(
            f"{label} mavjud emas: {path}",
            hint="Papkani qo'lda yarating — dastur uni o'zi yaratmaydi.",
        )
    if not path.is_dir():
        raise ConfigError(f"{label} papka emas: {path}")
