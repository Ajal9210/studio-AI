"""O'zgarmas audit log — hash-zanjirli amal tarixi.

Har bir yozuv oldingi yozuvning hash'ini o'z ichiga oladi::

    hash_n = sha256(prev_hash + canonical_json(entry_n))

Shu tufayli:

* satr o'chirilsa — keyingi satrning ``prev`` i mos kelmaydi;
* satr tahrirlansa — uning hash'i qayta hisoblanmaydi;
* satrlar o'rni almashtirilsa — ``seq`` va ``prev`` uziladi.

Fayl faqat :class:`~wedding_editor.core.safe_io.SafeWriter` orqali, faqat
``output`` ichidagi run papkasiga yoziladi. Yozish — **append-only**:
mavjud satr hech qachon o'zgartirilmaydi yoki o'chirilmaydi.

Halol chegara: HMAC imzosi hali yo'q. Hujumchi butun faylni (barcha hash'larni
qayta hisoblab) almashtirsa, zanjir o'z-o'zidan buni sezmaydi. Buni 1E
(approval tokenlar) bosqichida kalit bilan yopamiz.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from .errors import AuditIntegrityError, ConfigError
from .safe_io import SafeWriter

__all__ = [
    "AUDIT_RELATIVE",
    "AuditEntry",
    "AuditLog",
    "AuditVerification",
    "verify_chain",
]

AUDIT_RELATIVE: Final = "audit/audit.jsonl"
_GENESIS: Final = ""

# Kanonik JSON'ga kiradigan maydonlar (``hash`` dan tashqari).
_PAYLOAD_FIELDS: Final[tuple[str, ...]] = (
    "seq",
    "ts",
    "op",
    "actor",
    "result",
    "policy",
    "paths",
    "sha256",
    "meta",
    "prev",
)


def _compute_hash(prev: str, payload: Mapping[str, Any]) -> str:
    """``sha256(prev + kanonik_json(payload))``."""
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    material = prev.encode("utf-8") + canonical.encode("utf-8")
    return hashlib.sha256(material).hexdigest()


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Audit log'dagi bitta yozuv."""

    seq: int
    ts: str
    op: str
    actor: str
    result: str
    policy: str
    paths: tuple[str, ...]
    sha256: str | None
    meta: dict[str, Any] | None
    prev: str
    hash: str

    def payload(self) -> dict[str, Any]:
        """Hash hisoblashda ishlatiladigan maydonlar (``hash`` siz)."""
        return {
            "seq": self.seq,
            "ts": self.ts,
            "op": self.op,
            "actor": self.actor,
            "result": self.result,
            "policy": self.policy,
            "paths": list(self.paths),
            "sha256": self.sha256,
            "meta": self.meta,
            "prev": self.prev,
        }

    def to_dict(self) -> dict[str, Any]:
        return {**self.payload(), "hash": self.hash}

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AuditEntry:
        meta_raw = data.get("meta")
        meta = dict(meta_raw) if isinstance(meta_raw, Mapping) else None
        paths_raw = data.get("paths", [])
        paths = tuple(str(item) for item in paths_raw) if isinstance(paths_raw, list) else ()
        sha = data.get("sha256")
        return cls(
            seq=int(data["seq"]),
            ts=str(data["ts"]),
            op=str(data["op"]),
            actor=str(data["actor"]),
            result=str(data["result"]),
            policy=str(data["policy"]),
            paths=paths,
            sha256=None if sha is None else str(sha),
            meta=meta,
            prev=str(data["prev"]),
            hash=str(data["hash"]),
        )


@dataclass(frozen=True, slots=True)
class AuditVerification:
    """Muvaffaqiyatli tekshiruv natijasi."""

    entries: int
    last_hash: str


class AuditLog:
    """Bitta run uchun append-only, hash-zanjirli audit log.

    Parameters
    ----------
    writer:
        Run papkasiga yozuvchi (``SafeWriter``).
    policy_id:
        Himoya siyosatining identifikatori — har yozuvga qo'shiladi.
    actor:
        Standart aktor nomi (masalan ``cli.manifest``).
    relative:
        Run papkasi ichidagi nisbiy yo'l.
    """

    def __init__(
        self,
        writer: SafeWriter,
        *,
        policy_id: str = "",
        actor: str = "app",
        relative: str = AUDIT_RELATIVE,
    ) -> None:
        self._writer = writer
        self._relative = relative
        self._policy = policy_id
        self._actor = actor
        self._seq = 0
        self._prev = _GENESIS
        self._entries: list[AuditEntry] = []

        if writer.exists(relative):
            text = writer.path(relative).read_text(encoding="utf-8")
            restored = _parse_chain(text, source=str(writer.path(relative)))
            if restored:
                self._entries = restored
                self._seq = restored[-1].seq
                self._prev = restored[-1].hash

    @property
    def entries(self) -> tuple[AuditEntry, ...]:
        return tuple(self._entries)

    @property
    def last_hash(self) -> str:
        return self._prev

    def record(
        self,
        op: str,
        *,
        actor: str | None = None,
        paths: Iterable[str] = (),
        sha256: str | None = None,
        result: str = "ok",
        meta: Mapping[str, Any] | None = None,
    ) -> AuditEntry:
        """Yangi yozuv qo'shadi va uni qaytaradi.

        Yozish muvaffaqiyatli bo'lsagina ichki holat (``seq``, ``prev``)
        yangilanadi — xato bo'lsa zanjir buzilmaydi.
        """
        seq = self._seq + 1
        ts = datetime.now().astimezone().isoformat(timespec="milliseconds")
        payload: dict[str, Any] = {
            "seq": seq,
            "ts": ts,
            "op": op,
            "actor": actor or self._actor,
            "result": result,
            "policy": self._policy,
            "paths": [str(path) for path in paths],
            "sha256": sha256,
            "meta": dict(meta) if meta is not None else None,
            "prev": self._prev,
        }
        digest = _compute_hash(self._prev, payload)
        entry = AuditEntry(**payload, hash=digest)

        self._writer.append_line(self._relative, entry.to_json())

        self._seq = seq
        self._prev = digest
        self._entries.append(entry)
        return entry


def verify_chain(path: Path) -> AuditVerification:
    """Zanjirni boshidan oxirigacha qayta hisoblab tekshiradi.

    Raises
    ------
    ConfigError
        Fayl topilmadi.
    AuditIntegrityError
        Satr buzilgan, o'chirilgan, tahrirlangan yoki tartibi o'zgargan.
    """
    if not path.is_file():
        raise ConfigError(
            f"Audit log topilmadi: {path}",
            hint="Avval `wedding-editor protect manifest` bilan run boshlang.",
        )
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Audit logni o'qib bo'lmadi: {path}", hint=str(exc)) from exc

    entries = _parse_chain(text, source=str(path))
    last_hash = entries[-1].hash if entries else _GENESIS
    return AuditVerification(entries=len(entries), last_hash=last_hash)


def _parse_chain(text: str, *, source: str) -> list[AuditEntry]:
    """JSONL matnni tekshirib, yozuvlar ro'yxatini qaytaradi."""
    entries: list[AuditEntry] = []
    prev = _GENESIS

    for lineno, line in enumerate(text.splitlines(), start=1):
        location = f"{source}:{lineno}"
        if not line.strip():
            raise AuditIntegrityError(
                f"{location}: bo'sh satr — zanjir uzilgan.",
                hint="Audit log qo'lda tahrirlangan bo'lishi mumkin.",
            )
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AuditIntegrityError(
                f"{location}: JSON buzilgan.",
                hint=str(exc),
            ) from exc
        if not isinstance(raw, dict):
            raise AuditIntegrityError(f"{location}: yozuv obyekt emas.")

        missing = [name for name in (*_PAYLOAD_FIELDS, "hash") if name not in raw]
        if missing:
            raise AuditIntegrityError(f"{location}: majburiy maydonlar yo'q: {', '.join(missing)}.")

        payload = {name: raw[name] for name in _PAYLOAD_FIELDS}
        expected_seq = len(entries) + 1
        if payload["seq"] != expected_seq:
            raise AuditIntegrityError(
                f"{location}: seq={payload['seq']!r}, kutilgan {expected_seq} — satr o'chirilgan "
                "yoki tartibi buzilgan."
            )
        if payload["prev"] != prev:
            raise AuditIntegrityError(
                f"{location}: prev-hash oldingi yozuvga bog'lanmagan — zanjir uzilgan."
            )

        actual = _compute_hash(prev, payload)
        if raw["hash"] != actual:
            raise AuditIntegrityError(
                f"{location}: hash mos kelmadi — yozuv tahrirlangan.",
            )

        entries.append(AuditEntry.from_dict(raw))
        prev = actual

    return entries
