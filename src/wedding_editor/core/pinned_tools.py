"""Pinned tashqi dasturlar (ffmpeg/ffprobe) butunligini tekshirish (V4/V5).

Bu modul ``tools/ffmpeg/VERSION.lock`` da e'lon qilingan binarlarni o'qiydi va
ularning **hajmi + SHA-256** si e'lon qilingan qiymatlarga mos kelishini
ta'minlaydi. Tekshiruv — **o'z-o'ziga moslik** (self-consistency): tashqi
kutilgan qiymat ishlatilmaydi va B1 zaxira papkasi **o'qilmaydi**.

Kafolat (TOCTOU cheklovi): :meth:`PinnedTools.open_verified` faylni
``FILE_SHARE_READ`` bilan ochadi va exclusive handle ushlab turgan holda
**nom bog'lanishi + o'zgarmaslikni** ta'minlaydi — bayt-oqimni emas. Reparse
point (symlink/junction) ikki bosqichda rad etiladi: ``os.lstat`` (Python) va
``GetFileInformationByHandleEx`` (handle). Bu modul ``config.py`` ni import
qilmaydi (aylanishni oldini olish uchun).
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import hmac
import os
import re
import stat
import sys
from collections.abc import Iterator
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

from .errors import ToolIntegrityError
from .paths import normalize_path

__all__ = [
    "PROJECT_ROOT",
    "PinnedBinary",
    "PinnedTools",
    "VerifiedBinary",
    "load_pinned_tools",
]

# src/wedding_editor/core/pinned_tools.py -> [0]=core [1]=wedding_editor [2]=src [3]=root
PROJECT_ROOT: Final[Path] = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))

_FFMPEG_RELATIVE: Final = Path("tools") / "ffmpeg"
_BIN_DIR_NAME: Final = "bin"
_LOCK_NAME: Final = "VERSION.lock"
_REQUIRED_BINARIES: Final[tuple[str, ...]] = ("ffmpeg.exe", "ffprobe.exe")
_REQUIRED_ROOT_KEYS: Final[tuple[str, ...]] = ("version", "source", "pinned_at_utc", "binaries")
_HEX64: Final = re.compile(r"\A[0-9a-fA-F]{64}\Z")
_CHUNK: Final = 1024 * 1024

# --- Win32 konstantalari (faqat o'qish uchun handle) ---------------------------
_GENERIC_READ: Final = 0x80000000
_FILE_SHARE_READ: Final = 0x00000001
_OPEN_EXISTING: Final = 3
_FILE_FLAG_OPEN_REPARSE_POINT: Final = 0x00200000
_FILE_ATTRIBUTE_REPARSE_POINT: Final = 0x00000400
_FILE_ATTRIBUTE_TAG_INFO_CLASS: Final = 9
_INVALID_HANDLE_VALUE: Final = ctypes.c_void_p(-1).value


class _FileAttributeTagInfo(ctypes.Structure):
    _fields_ = (
        ("FileAttributes", wintypes.DWORD),
        ("ReparseTag", wintypes.DWORD),
    )


_kernel32: Any | None = None
if os.name == "nt":
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateFileW.restype = wintypes.HANDLE
    _kernel32.CreateFileW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    _kernel32.ReadFile.restype = wintypes.BOOL
    _kernel32.ReadFile.argtypes = (
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    )
    _kernel32.GetFileSizeEx.restype = wintypes.BOOL
    _kernel32.GetFileSizeEx.argtypes = (wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong))
    _kernel32.GetFileInformationByHandleEx.restype = wintypes.BOOL
    _kernel32.GetFileInformationByHandleEx.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def _win32_kernel32() -> Any:
    """Return the Win32 API handle only on Windows, without import-time OS coupling."""
    if _kernel32 is None:
        raise ToolIntegrityError("Exclusive pinned handle faqat Windows'da ishlaydi.")
    return _kernel32


@dataclass(frozen=True, slots=True)
class PinnedBinary:
    """VERSION.lock da e'lon qilingan bitta binar."""

    name: str
    path: Path
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class VerifiedBinary:
    """Exclusive handle ushlab turilganda tasdiqlangan binar haqidagi ma'lumot."""

    name: str
    path: Path
    size: int
    sha256: str


@dataclass(frozen=True, slots=True)
class PinnedTools:
    """VERSION.lock va pinned binarlar to'plami (o'zgarmas)."""

    root: Path
    lock_path: Path
    version: str
    binaries: tuple[PinnedBinary, ...]

    @property
    def names(self) -> frozenset[str]:
        """E'lon qilingan binar nomlari."""
        return frozenset(binary.name for binary in self.binaries)

    def binary(self, name: str) -> PinnedBinary:
        """Nom bo'yicha e'lon qilingan binarni qaytaradi; bo'lmasa xato."""
        target = name.casefold()
        for binary in self.binaries:
            if binary.name.casefold() == target:
                return binary
        raise ToolIntegrityError(
            f"Pinned binar e'lon qilinmagan: {name}",
            hint="Faqat VERSION.lock'da e'lon qilingan binarlar ishga tushadi.",
        )

    def verify(self) -> None:
        """Barcha e'lon qilingan binarlarning hajmi va SHA-256 sini tekshiradi."""
        for binary in self.binaries:
            _verify_binary(binary, self.root)

    @contextlib.contextmanager
    def open_verified(self, name: str) -> Iterator[VerifiedBinary]:
        """Binarni exclusive handle bilan ochadi va handle ushlab turib tekshiradi.

        Handle ``subprocess.run`` davomida ushlab turiladi — shu vaqt ichida fayl
        almashtirilishi yoki o'chirilishi (share rejimi tufayli) mumkin emas.
        """
        binary = self.binary(name)
        resolved = _assert_regular_file(binary.path, self.root)
        handle = _open_exclusive(resolved)
        try:
            _assert_handle_not_reparse(handle)
            size = _handle_size(handle)
            if size != binary.size:
                raise ToolIntegrityError(
                    f"Pinned binar hajmi mos emas: {binary.name} ({size} != {binary.size})"
                )
            digest = _hash_handle(handle)
            if not hmac.compare_digest(digest, binary.sha256):
                raise ToolIntegrityError(f"Pinned binar SHA-256 mos emas: {binary.name}")
            yield VerifiedBinary(name=binary.name, path=resolved, size=size, sha256=digest)
        finally:
            _close_handle(handle)


def load_pinned_tools(tools_dir: Path | str | None = None) -> PinnedTools:
    """VERSION.lock ni o'qib, tekshirilmagan :class:`PinnedTools` qaytaradi.

    ``tools_dir`` — ``bin`` papkasi (masalan ``tools/ffmpeg/bin``). Berilmasa,
    loyiha ichidagi standart manzil ishlatiladi.
    """
    if tools_dir is None:
        root = normalize_path(PROJECT_ROOT / _FFMPEG_RELATIVE / _BIN_DIR_NAME)
    else:
        root = normalize_path(tools_dir)
    lock_path = normalize_path(root.parent / _LOCK_NAME)
    version, binaries = _load_lock(lock_path, root)
    return PinnedTools(root=root, lock_path=lock_path, version=version, binaries=binaries)


def _load_lock(lock_path: Path, root: Path) -> tuple[str, tuple[PinnedBinary, ...]]:
    try:
        text = lock_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ToolIntegrityError(f"VERSION.lock o'qilmadi: {lock_path}", hint=str(exc)) from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ToolIntegrityError("VERSION.lock YAML sintaksisi buzilgan.", hint=str(exc)) from exc
    if not isinstance(data, dict):
        raise ToolIntegrityError("VERSION.lock ildizi mapping (obyekt) bo'lishi kerak.")
    for key in _REQUIRED_ROOT_KEYS:
        if key not in data:
            raise ToolIntegrityError(f"VERSION.lock'da '{key}' kaliti yo'q.")
    version = data["version"]
    if not isinstance(version, str) or not version.strip():
        raise ToolIntegrityError(
            "VERSION.lock 'version' qiymati bo'sh bo'lmagan satr bo'lishi kerak."
        )
    section = data["binaries"]
    if not isinstance(section, dict):
        raise ToolIntegrityError("VERSION.lock 'binaries' bo'limi mapping bo'lishi kerak.")
    for required in _REQUIRED_BINARIES:
        if required not in section:
            raise ToolIntegrityError(f"VERSION.lock'da '{required}' e'lon qilinmagan.")
    binaries = tuple(_parse_entry(name, section[name], root) for name in sorted(section, key=str))
    return version.strip(), binaries


def _parse_entry(name: Any, spec: Any, root: Path) -> PinnedBinary:
    if not isinstance(name, str) or not name:
        raise ToolIntegrityError("VERSION.lock binar nomi satr bo'lishi kerak.")
    if not isinstance(spec, dict):
        raise ToolIntegrityError(f"VERSION.lock '{name}' yozuvi mapping bo'lishi kerak.")
    extra = sorted(str(key) for key in spec if key not in {"size", "sha256"})
    if extra:
        raise ToolIntegrityError(f"VERSION.lock '{name}' yozuvida kutilmagan kalit(lar): {extra}")
    if "size" not in spec:
        raise ToolIntegrityError(f"VERSION.lock '{name}' uchun 'size' yo'q.")
    if "sha256" not in spec:
        raise ToolIntegrityError(f"VERSION.lock '{name}' uchun 'sha256' yo'q.")
    size = spec["size"]
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise ToolIntegrityError(f"VERSION.lock '{name}' hajmi musbat butun son bo'lishi kerak.")
    digest = spec["sha256"]
    if not isinstance(digest, str) or not _HEX64.match(digest):
        raise ToolIntegrityError(f"VERSION.lock '{name}' sha256 64 belgili hex bo'lishi kerak.")
    return PinnedBinary(name=name, path=root / name, size=size, sha256=digest.lower())


def _assert_regular_file(path: Path, root: Path) -> Path:
    """Reparse/symlink va papkadan chiqishni fail-closed rad etadi."""
    try:
        info = os.lstat(path)
    except OSError as exc:
        raise ToolIntegrityError(f"Pinned binar topilmadi: {path}", hint=str(exc)) from exc
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", False):
        raise ToolIntegrityError(f"Pinned binar reparse point (symlink/junction): {path}")
    try:
        root_info = os.lstat(root)
    except OSError as exc:
        raise ToolIntegrityError(f"Tools papkasi topilmadi: {root}", hint=str(exc)) from exc
    if stat.S_ISLNK(root_info.st_mode) or getattr(root_info, "st_reparse_tag", False):
        raise ToolIntegrityError(f"Tools papkasi reparse point: {root}")
    if normalize_path(path.parent) != root:
        raise ToolIntegrityError(f"Pinned binar tools papkasida emas: {path}")
    resolved = normalize_path(path)
    if resolved.parent != root or not resolved.is_relative_to(root):
        raise ToolIntegrityError(f"Pinned binar tools papkasidan chiqadi: {resolved}")
    if not os.path.isfile(resolved):
        raise ToolIntegrityError(f"Pinned binar oddiy fayl emas: {resolved}")
    return resolved


def _verify_binary(binary: PinnedBinary, root: Path) -> None:
    resolved = _assert_regular_file(binary.path, root)
    try:
        actual_size = os.stat(resolved).st_size
    except OSError as exc:
        raise ToolIntegrityError(f"Pinned binar o'qilmadi: {resolved}", hint=str(exc)) from exc
    if actual_size != binary.size:
        raise ToolIntegrityError(
            f"Pinned binar hajmi mos emas: {binary.name} ({actual_size} != {binary.size})"
        )
    digest = _sha256_file(resolved)
    if not hmac.compare_digest(digest, binary.sha256):
        raise ToolIntegrityError(f"Pinned binar SHA-256 mos emas: {binary.name}")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _open_exclusive(path: Path) -> int:
    if os.name != "nt":  # pragma: no cover - loyiha faqat Windows uchun
        raise ToolIntegrityError("Exclusive pinned handle faqat Windows'da ishlaydi.")
    kernel32 = _win32_kernel32()
    handle = kernel32.CreateFileW(
        str(path),
        _GENERIC_READ,
        _FILE_SHARE_READ,
        None,
        _OPEN_EXISTING,
        _FILE_FLAG_OPEN_REPARSE_POINT,
        None,
    )
    if not handle or handle == _INVALID_HANDLE_VALUE:
        raise ToolIntegrityError(
            f"Pinned binar ochilmadi: {path}",
            hint=ctypes.FormatError(ctypes.get_last_error()),
        )
    return int(handle)


def _assert_handle_not_reparse(handle: int) -> None:
    info = _FileAttributeTagInfo()
    ok = _win32_kernel32().GetFileInformationByHandleEx(
        handle, _FILE_ATTRIBUTE_TAG_INFO_CLASS, ctypes.byref(info), ctypes.sizeof(info)
    )
    if not ok:
        raise ToolIntegrityError(
            "Pinned binar atributlari o'qilmadi.",
            hint=ctypes.FormatError(ctypes.get_last_error()),
        )
    if info.FileAttributes & _FILE_ATTRIBUTE_REPARSE_POINT:
        raise ToolIntegrityError("Pinned binar reparse point (handle tekshiruvi).")


def _handle_size(handle: int) -> int:
    size = ctypes.c_longlong(0)
    if not _win32_kernel32().GetFileSizeEx(handle, ctypes.byref(size)):
        raise ToolIntegrityError(
            "Pinned binar hajmi o'qilmadi.",
            hint=ctypes.FormatError(ctypes.get_last_error()),
        )
    return int(size.value)


def _hash_handle(handle: int) -> str:
    digest = hashlib.sha256()
    buffer = ctypes.create_string_buffer(_CHUNK)
    read = wintypes.DWORD(0)
    while True:
        if not _win32_kernel32().ReadFile(handle, buffer, _CHUNK, ctypes.byref(read), None):
            raise ToolIntegrityError(
                "Pinned binar o'qilmadi.",
                hint=ctypes.FormatError(ctypes.get_last_error()),
            )
        if read.value == 0:
            break
        digest.update(buffer.raw[: read.value])
    return digest.hexdigest()


def _close_handle(handle: int) -> None:
    if handle:
        _win32_kernel32().CloseHandle(handle)
