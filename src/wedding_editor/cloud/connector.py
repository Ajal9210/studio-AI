"""Authenticated metadata-only client for Studio AI Cloud.

This module deliberately has no media upload, filesystem scanning, or path
serialization capability. Error reporting sends only allowlisted diagnostic metadata. The cloud receives task metadata only; source media
continues to be processed by the local desktop application.
"""

from __future__ import annotations

import json
import math
import os
import platform
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


DEFAULT_CLOUD_API_URL = "https://studio-ai-api-beta-l695.onrender.com"
DEFAULT_CLOUD_DISCOVERY_URL = "https://studio-ai-web-beta-l695.onrender.com/.well-known/studio-ai.json"


class CloudConnectorError(RuntimeError):
    """A safe, user-displayable cloud connection error."""


# Client-side copy of the Cloud API metadata privacy contract.
FORBIDDEN_METADATA_KEYS = frozenset(
    {
        "file_path", "media_path", "absolute_path", "filename", "file_name",
        "filepath", "media_bytes", "file_bytes", "binary", "thumbnail", "project_file",
        "source_path", "output_path", "local_path", "relative_path", "folder_path",
        "directory", "file_uri", "media_uri", "source_uri", "local_uri", "path",
    }
)
SENSITIVE_KEY_SUFFIXES = (
    "_path", "_file", "_filename", "_uri", "_directory", "_folder", "_bytes",
)
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
LOCAL_PATH_PATTERN = re.compile(
    r"\bfile:|\\\\|(?<![A-Za-z0-9+.-])[A-Za-z]:[\\/]"
    r"|/(?:Users|home|mnt|Volumes|private|var|tmp|opt|root|srv|media)/"
    r"|(?<![A-Za-z0-9._])\.\.?[\\/]|(?<![A-Za-z0-9])[~][\\/]"
    r"|\.(?:mp4|m4v|mov|mts|mxf|avi|mkv|webm|wav|mp3|aac|flac|aiff|aif"
    r"|prproj|prtextstyle|aep|aepx|psd|png|jpe?g|tiff?|heic|heif|dng|cr2"
    r"|cr3|nef|arw|raf|braw|r3d|exr|dpx|prores)(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _normalize_metadata_key(key: object) -> str:
    spaced = CAMEL_BOUNDARY.sub("_", str(key).strip())
    return re.sub(r"[^a-z0-9]+", "_", spaced.lower()).strip("_")


def _is_forbidden_metadata_key(key: object) -> bool:
    normalized = _normalize_metadata_key(key)
    return normalized in FORBIDDEN_METADATA_KEYS or normalized.endswith(SENSITIVE_KEY_SUFFIXES)


def desktop_capabilities(*, premiere_bridge_active: bool) -> list[str]:
    """Advertise only integrations that are actually active on this desktop.

    Local media analysis and rendering are not Cloud task-worker capabilities.
    The Cloud worker is not wired into the GUI yet, so those task capabilities
    must not be advertised or the API could route work to a device that cannot
    execute it. Premiere Bridge is advertised only while its local server runs.
    """
    return ["premiere-bridge"] if premiere_bridge_active else []


@dataclass(frozen=True, slots=True)
class CloudConfig:
    base_url: str
    access_token: str
    timeout_seconds: float = 12.0
    app_version: str = "0.0.1.1"

    @classmethod
    def from_environment(cls) -> CloudConfig:
        return cls(
            base_url=os.environ.get("STUDIO_AI_CLOUD_URL", DEFAULT_CLOUD_API_URL).strip() or DEFAULT_CLOUD_API_URL,
            access_token=os.environ.get("STUDIO_AI_ACCESS_TOKEN", "").strip(),
            timeout_seconds=float(os.environ.get("STUDIO_AI_CLOUD_TIMEOUT", "12")),
            app_version=os.environ.get("STUDIO_AI_APP_VERSION", "0.0.1.1").strip(),
        )

    def validated_base_url(self) -> str:
        if not self.base_url:
            raise CloudConnectorError("Studio AI Cloud manzili sozlanmagan.")
        if not isinstance(self.base_url, str):
            raise CloudConnectorError("Studio AI Cloud manzili noto'g'ri.")
        try:
            parsed = urllib.parse.urlsplit(self.base_url)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as exc:
            raise CloudConnectorError("Studio AI Cloud manzili noto'g'ri.") from exc
        local_http = parsed.scheme == "http" and hostname in {
            "127.0.0.1", "localhost", "::1",
        }
        if parsed.scheme != "https" and not local_http:
            raise CloudConnectorError("Cloud ulanishi HTTPS orqali bo'''lishi kerak.")
        if (
            not parsed.netloc
            or not hostname
            or (port is not None and not 1 <= port <= 65535)
            or parsed.path not in {"", "/"}
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise CloudConnectorError("Studio AI Cloud manzili noto'''g'''ri.")
        if (
            not isinstance(self.access_token, str) or not self.access_token
            or len(self.access_token) > 4096
            or any(ord(char) < 33 or ord(char) > 126 for char in self.access_token)
        ):
            raise CloudConnectorError("Cloud hisobiga kirish tokeni yaroqsiz.")
        if not isinstance(self.app_version, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}", self.app_version
        ):
            raise CloudConnectorError("Studio AI versiya belgisi yaroqsiz.")
        if not math.isfinite(self.timeout_seconds) or not 1 <= self.timeout_seconds <= 60:
            raise CloudConnectorError("Cloud timeout 1 va 60 soniya oralig'''ida bo'''lishi kerak.")
        return self.base_url.rstrip("/")


class CloudConnector:
    """Small API client that exchanges metadata and never reads local media."""

    _SAFE_DEVICE_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
    _SAFE_TASK_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

    def __init__(self, config: CloudConfig) -> None:
        self._config = config
        self._base_url = config.validated_base_url()

    @staticmethod
    def discover_base_url(timeout_seconds: float = 8.0) -> str:
        """Discover the API origin without asking desktop users to enter it."""
        configured = os.environ.get("STUDIO_AI_CLOUD_URL", "").strip()
        if configured:
            return CloudConfig(configured, "discovery-placeholder").validated_base_url()
        request = urllib.request.Request(
            DEFAULT_CLOUD_DISCOVERY_URL,
            headers={"Accept": "application/json", "User-Agent": "StudioAI-Desktop/0.0.1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                raw = response.read(16_385)
            if len(raw) > 16_384:
                raise CloudConnectorError("Cloud manzilini aniqlash javobi juda katta.")
            payload = json.loads(raw.decode("utf-8"))
            candidate = payload.get("api_base_url") if isinstance(payload, dict) else None
            if not isinstance(candidate, str):
                raise CloudConnectorError("Cloud manzilini aniqlash javobi noto'g'ri.")
            return CloudConfig(candidate.strip(), "discovery-placeholder").validated_base_url()
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError, OSError, CloudConnectorError):
            return DEFAULT_CLOUD_API_URL

    @classmethod
    def login(
        cls, base_url: str, email: str, password: str, timeout_seconds: float = 12.0
    ) -> dict[str, Any]:
        """Authenticate without persisting the password; return the short-lived session."""
        clean_email = email.strip().lower()
        if not clean_email or len(clean_email) > 320 or not password or len(password) > 256:
            raise CloudConnectorError("Email yoki parol formati noto'g'ri.")
        config = CloudConfig(base_url, "login-placeholder", timeout_seconds)
        base = config.validated_base_url()
        body = json.dumps(
            {"email": clean_email, "password": password}, separators=(",", ":")
        ).encode("utf-8")
        request = urllib.request.Request(
            base + "/api/v1/auth/desktop/login",
            data=body,
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "User-Agent": "StudioAI-Desktop/" + config.app_version,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise CloudConnectorError("Cloud javobi ruxsat etilgan hajmdan katta.")
            data = json.loads(raw.decode("utf-8"))
            if (
                not isinstance(data, dict)
                or data.get("authenticated") is not True
                or not isinstance(data.get("access_token"), str)
                or not data["access_token"]
            ):
                raise CloudConnectorError("Cloud login javobi kutilgan formatda emas.")
            return data
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise CloudConnectorError("Email yoki parol noto'g'ri.") from exc
            raise CloudConnectorError(f"Cloud login bajarilmadi (HTTP {exc.code}).") from exc
        except urllib.error.URLError as exc:
            raise CloudConnectorError("Studio AI Cloud bilan aloqa o'rnatilmadi.") from exc
        except (TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise CloudConnectorError("Cloud login javobini o'qib bo'lmadi.") from exc

    def report_error(self, *, error_code: str, safe_message: str, action: str, fingerprint: str) -> dict[str, Any]:
        """Send only approved diagnostic metadata, never paths, media or tracebacks."""
        if (not re.fullmatch(r"[A-Z0-9_]{1,64}", error_code)
                or not safe_message or len(safe_message) > 500
                or not re.fullmatch(r"[a-z0-9_]{1,64}", action)
                or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)):
            raise CloudConnectorError("Diagnostika maydonlari noto'g'ri.")
        return self._request("POST", "/diagnostics/report", {
            "app_version": self._config.app_version,
            "platform": platform.system().lower()[:32],
            "error_code": error_code,
            "safe_message": safe_message,
            "action": action,
            "fingerprint": fingerprint,
        })

    def logout(self) -> dict[str, Any]:
        return self._request("POST", "/auth/logout", {})

    def register_device(
        self, device_id: str, capabilities: list[str] | None = None
    ) -> dict[str, Any]:
        self._validate_device_id(device_id)
        safe_capabilities = sorted({self._safe_label(item) for item in (capabilities or [])})
        return self._request(
            "POST",
            "/devices/register",
            {
                "device_id": device_id,
                "app_version": self._config.app_version,
                "platform": platform.system().lower(),
                "capabilities": [item for item in safe_capabilities if item][:32],
            },
        )

    def heartbeat(self, device_id: str, state: str = "ready") -> dict[str, Any]:
        self._validate_device_id(device_id)
        if state not in {"ready", "busy", "offline"}:
            raise CloudConnectorError("Qurilma holati ruxsat etilmagan.")
        return self._request(
            "POST",
            "/devices/heartbeat",
            {
                "device_id": device_id,
                "app_version": self._config.app_version,
                "state": state,
            },
        )

    def get_license(self) -> dict[str, Any]:
        """Fetch the authenticated account's selected Studio AI feature modules."""
        return self._request("GET", "/licenses/me")

    def list_tasks(self, limit: int = 20) -> dict[str, Any]:
        if not 1 <= limit <= 100:
            raise CloudConnectorError("Vazifalar soni 1 dan 100 gacha bo'''lishi kerak.")
        return self._request("GET", f"/tasks?limit={limit}")

    def claim_task(
        self, device_id: str, supported_task_types: list[str] | None = None
    ) -> dict[str, Any]:
        self._validate_device_id(device_id)
        payload: dict[str, Any] = {"device_id": device_id}
        if supported_task_types is not None:
            allowed = {
                "creative_plan", "media_analysis", "storyboard", "script", "audio_analysis"
            }
            if (
                not supported_task_types
                or len(supported_task_types) != len(set(supported_task_types))
                or any(item not in allowed for item in supported_task_types)
            ):
                raise CloudConnectorError("Qo'llab-quvvatlanadigan vazifa turlari noto'g'ri.")
            payload["supported_task_types"] = list(supported_task_types)
        return self._request("POST", "/tasks/claim", payload)

    def complete_task(
        self, task_id: str, device_id: str, result: Mapping[str, Any]
    ) -> dict[str, Any]:
        self._validate_task_id(task_id)
        self._validate_device_id(device_id)
        safe_result = self._metadata_only(result)
        encoded = json.dumps(safe_result, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        if len(encoded) > 64 * 1024:
            raise CloudConnectorError("Vazifa natijasi 64 KB metama'lumot chegarasidan oshdi.")
        return self._request(
            "POST",
            f"/tasks/{task_id}/complete",
            {"device_id": device_id, "result": safe_result},
        )

    def fail_task(self, task_id: str, device_id: str, error: str) -> dict[str, Any]:
        self._validate_task_id(task_id)
        self._validate_device_id(device_id)
        safe_error = str(error).strip()[:1000]
        if not safe_error:
            raise CloudConnectorError("Vazifa xatosi bo'sh bo'lishi mumkin emas.")
        if self._contains_local_path(safe_error):
            raise CloudConnectorError("Cloud vazifa xabariga lokal fayl yo'li yuborilmaydi.")
        return self._request(
            "POST",
            f"/tasks/{task_id}/fail",
            {"device_id": device_id, "error": safe_error},
        )

    def get_task(self, task_id: str) -> dict[str, Any]:
        self._validate_task_id(task_id)
        return self._request("GET", f"/tasks/{task_id}")

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        self._validate_task_id(task_id)
        return self._request("POST", f"/tasks/{task_id}/cancel", {})

    @staticmethod
    def _validate_device_id(device_id: str) -> None:
        if not CloudConnector._SAFE_DEVICE_ID.fullmatch(device_id):
            raise CloudConnectorError("Qurilma identifikatori noto'''g'''ri.")

    @staticmethod
    def _validate_task_id(task_id: str) -> None:
        if not CloudConnector._SAFE_TASK_ID.fullmatch(task_id):
            raise CloudConnectorError("Vazifa identifikatori noto'''g'''ri.")

    @staticmethod
    def _contains_local_path(value: str) -> bool:
        return bool(LOCAL_PATH_PATTERN.search(value))

    @staticmethod
    def _safe_label(value: str) -> str:
        return "".join(ch for ch in str(value) if ch.isalnum() or ch in "._-")[:48]

    @staticmethod
    def _metadata_only(value: Mapping[str, Any]) -> dict[str, Any]:
        def validate(item: Any, depth: int = 0) -> Any:
            if depth > 8:
                raise CloudConnectorError("Vazifa natijasi juda chuqur ichma-ich tuzilgan.")
            if isinstance(item, Mapping):
                result: dict[str, Any] = {}
                for key, child in item.items():
                    clean_key = str(key)
                    if _is_forbidden_metadata_key(clean_key):
                        raise CloudConnectorError(
                            "Cloud natijasiga lokal fayl maydonlari kiritilmaydi."
                        )
                    result[clean_key[:128]] = validate(child, depth + 1)
                return result
            if isinstance(item, (list, tuple)):
                if len(item) > 1000:
                    raise CloudConnectorError("Cloud natijasidagi ro'yxat juda katta.")
                return [validate(child, depth + 1) for child in item]
            if isinstance(item, str):
                if CloudConnector._contains_local_path(item):
                    raise CloudConnectorError(
                        "Cloud natijasida lokal fayl yo'li bo'lishi mumkin emas."
                    )
                if len(item) > 16_384:
                    raise CloudConnectorError("Cloud natijasidagi matn juda uzun.")
                return item
            if item is None or isinstance(item, (bool, int)):
                return item
            if isinstance(item, float):
                if not math.isfinite(item):
                    raise CloudConnectorError("Cloud natijasida NaN yoki cheksiz son bo'lishi mumkin emas.")
                return item
            raise CloudConnectorError("Cloud natijasida faqat JSON metama'lumot bo'lishi mumkin.")

        if not isinstance(value, Mapping):
            raise CloudConnectorError("Cloud natijasi JSON obyekt bo'lishi kerak.")
        return validate(value)

    def _request(
        self, method: str, path: str, payload: Mapping[str, Any] | None = None
    ) -> dict[str, Any]:
        url = self._base_url + "/api/v1" + path
        body = (
            None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        )
        request = urllib.request.Request(
            url,
            data=body,
            method=method,
            headers={
                "Authorization": "Bearer " + self._config.access_token,
                "Accept": "application/json",
                **({"Content-Type": "application/json"} if body is not None else {}),
                "User-Agent": "StudioAI-Desktop/" + self._config.app_version,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self._config.timeout_seconds) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise CloudConnectorError("Cloud javobi ruxsat etilgan hajmdan katta.")
                data = json.loads(raw.decode("utf-8")) if raw else {}
                if not isinstance(data, dict):
                    raise CloudConnectorError("Cloud javobi kutilgan formatda emas.")
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                raise CloudConnectorError("Cloud sessiyasi tugagan. Qayta tizimga kiring.") from exc
            if exc.code == 403:
                raise CloudConnectorError("Bu qurilma uchun Cloud ruxsati yo'''q.") from exc
            if exc.code == 404:
                raise CloudConnectorError("Cloud API manzili topilmadi.") from exc
            raise CloudConnectorError(f"Cloud so'''rovi bajarilmadi (HTTP {exc.code}).") from exc
        except urllib.error.URLError as exc:
            raise CloudConnectorError("Studio AI Cloud bilan aloqa o'''rnatilmadi.") from exc
        except (TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise CloudConnectorError("Cloud javobini o'''qib bo'''lmadi.") from exc
