"""Windows-protected cloud credentials and non-secret local device settings."""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Any

_MAGIC = b"STUDIOAI-DPAPI-1:"
_DEVICE_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class TokenStoreError(RuntimeError):
    """A cloud session could not be safely read or written."""


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi_transform(data: bytes, *, protect: bool) -> bytes:
    if os.name != "nt":
        raise TokenStoreError("Cloud token saqlash uchun Windows DPAPI talab qilinadi.")
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = ctypes.c_int
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob),
        ctypes.POINTER(ctypes.c_wchar_p),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    source = ctypes.create_string_buffer(data)
    input_blob = _DataBlob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
    output_blob = _DataBlob()
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(input_blob),
            "Studio AI Cloud session",
            None,
            None,
            None,
            0x1,
            ctypes.byref(output_blob),
        )
    else:
        description = ctypes.c_wchar_p()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(input_blob),
            ctypes.byref(description),
            None,
            None,
            None,
            0x1,
            ctypes.byref(output_blob),
        )
    if not ok:
        raise TokenStoreError("Windows himoyalangan tokenni qayta ishlay olmadi.")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)


def _protect(data: bytes) -> bytes:
    return _dpapi_transform(data, protect=True)


def _unprotect(data: bytes) -> bytes:
    return _dpapi_transform(data, protect=False)


def default_data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA")
    if root:
        return Path(root) / "StudioAI"
    return Path.home() / "AppData" / "Local" / "StudioAI"


class CloudSessionStore:
    """Stores bearer tokens encrypted for the current Windows user only."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or default_data_dir()
        self.token_path = self.data_dir / "cloud-session.bin"
        self.settings_path = self.data_dir / "cloud-settings.json"
        self._lock = threading.RLock()

    def save_token(self, token: str) -> None:
        with self._lock:
            if not isinstance(token, str) or not token.strip() or len(token) > 4096:
                raise TokenStoreError("Cloud token formati noto'g'ri.")
            self._atomic_write(
                self.token_path, _MAGIC + _protect(token.strip().encode("utf-8"))
            )

    def load_token(self) -> str | None:
        with self._lock:
            try:
                payload = self.token_path.read_bytes()
            except FileNotFoundError:
                return None
            except OSError as exc:
                raise TokenStoreError("Cloud sessiya faylini o'qib bo'lmadi.") from exc
            if not payload.startswith(_MAGIC):
                raise TokenStoreError(
                    "Cloud sessiya fayli tanilmadi va xavfsizlik uchun ochilmadi."
                )
            try:
                token = _unprotect(payload[len(_MAGIC) :]).decode("utf-8")
            except (UnicodeDecodeError, OSError) as exc:
                raise TokenStoreError("Cloud sessiyasini ochib bo'lmadi.") from exc
            if not token or len(token) > 4096:
                raise TokenStoreError("Cloud sessiya qiymati yaroqsiz.")
            return token

    def load_session(self) -> tuple[dict[str, Any], str | None]:
        """Read settings and token under one lock so callers never mix sessions."""
        with self._lock:
            return self.load_settings(), self.load_token()

    def clear_token(self) -> None:
        with self._lock:
            with contextlib.suppress(FileNotFoundError):
                self.token_path.unlink()

    def load_settings(self) -> dict[str, Any]:
        with self._lock:
            try:
                value = json.loads(self.settings_path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (OSError, json.JSONDecodeError) as exc:
                raise TokenStoreError("Cloud sozlamalarini o'qib bo'lmadi.") from exc
            return value if isinstance(value, dict) else {}

    @staticmethod
    def _settings_payload(values: dict[str, Any]) -> bytes:
        safe = {
            "base_url": str(values.get("base_url", "")).strip()[:512],
            "device_id": str(values.get("device_id", "")).strip()[:128],
            # Default-deny: missing/invalid values never grant upload consent.
            "diagnostics_upload_consent": values.get("diagnostics_upload_consent") is True,
        }
        return json.dumps(safe, ensure_ascii=True, sort_keys=True).encode("utf-8")

    def save_settings(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._atomic_write(self.settings_path, self._settings_payload(values))

    def save_session(self, token: str | None, values: dict[str, Any]) -> None:
        """Replace token/settings together; roll the token back if settings cannot commit."""
        with self._lock:
            token_payload: bytes | None = None
            previous_token: bytes | None = None
            if token is not None:
                if not isinstance(token, str) or not token.strip() or len(token) > 4096:
                    raise TokenStoreError("Cloud token formati noto'g'ri.")
                token_payload = _MAGIC + _protect(token.strip().encode("utf-8"))
                try:
                    previous_token = self.token_path.read_bytes()
                except FileNotFoundError:
                    previous_token = None
                except OSError as exc:
                    raise TokenStoreError(
                        "Cloud sessiyasini yangilashdan oldin eski holatni o'qib bo'lmadi."
                    ) from exc

            settings_payload = self._settings_payload(values)
            if token_payload is not None:
                self._atomic_write(self.token_path, token_payload)
            try:
                self._atomic_write(self.settings_path, settings_payload)
            except TokenStoreError:
                if token_payload is not None:
                    try:
                        if previous_token is None:
                            with contextlib.suppress(FileNotFoundError):
                                self.token_path.unlink()
                        else:
                            self._atomic_write(self.token_path, previous_token)
                    except (OSError, TokenStoreError) as rollback_error:
                        raise TokenStoreError(
                            "Cloud sessiyasini xavfsiz tiklab bo'lmadi; qayta login talab qilinadi."
                        ) from rollback_error
                raise

    def load_or_create_device_id(self) -> str:
        with self._lock:
            settings = self.load_settings()
            current = settings.get("device_id")
            if isinstance(current, str) and _DEVICE_ID.fullmatch(current):
                return current
            device_id = "studio-" + uuid.uuid4().hex
            settings["device_id"] = device_id
            self.save_settings(settings)
            return device_id

    def _atomic_write(self, path: Path, payload: bytes) -> None:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".tmp")
            with temporary.open("wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as exc:
            raise TokenStoreError("Cloud sozlamasini xavfsiz saqlab bo'lmadi.") from exc
