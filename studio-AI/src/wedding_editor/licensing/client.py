"""Local signed entitlement storage, cloud desktop sync, and evaluation helpers."""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import os
import re
import socket
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, get_args

from .models import (
    BASE_FEATURE_SLOTS,
    MAX_FEATURE_SLOTS,
    OFFLINE_PAID_GRACE_SECONDS,
    LicenseDecision,
    LicensePlan,
)
from .verifier import LicenseVerificationError, LicenseVerifier

DEFAULT_CLOUD_URL = (
    os.environ.get(
        "STUDIO_AI_CLOUD_URL",
        "https://ais-pre-3geas5vzfz5idyrjm4bocg-48579416303.asia-east1.run.app",
    )
    .strip()
    .rstrip("/")
)

_DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_KEY_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")
_VALID_PLANS = frozenset(get_args(LicensePlan))
_MAX_CLOUD_RESPONSE_BYTES = 64 * 1024
_CLOUD_SESSION_SCHEMA = "studio-ai-cloud-session/1"
_CLOUD_SESSION_FILENAME = "cloud_session.json"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})


def default_license_dir() -> Path:
    """Return per-user local license directory outside SOURCE and OUTPUT roots."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KarimovProduction" / "AIEditor" / "license"
    return Path.home() / "AppData" / "Local" / "KarimovProduction" / "AIEditor" / "license"


def _validate_cloud_url(raw_url: str | None) -> str:
    candidate = (raw_url if raw_url is not None else DEFAULT_CLOUD_URL).strip().rstrip("/")
    if not candidate:
        raise ValueError("Bulut server manzili ko'rsatilmagan.")
    parsed = urllib.parse.urlparse(candidate)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Bulut server manzilida qo'shimcha parametr yoki parol bo'lmasligi kerak.")
    if not host:
        raise ValueError("Bulut server manzili noto'g'ri.")
    if scheme == "https":
        return candidate
    if scheme == "http" and host in _LOOPBACK_HOSTS:
        return candidate
    raise ValueError("Bulut server manzili HTTPS (yoki lokal 127.0.0.1/localhost) bo'lishi kerak.")


def _session_integrity_tag(
    *,
    device_id: str,
    email: str,
    cloud_url: str,
    verified_at: int,
    entitlement: dict[str, Any],
) -> str:
    canonical = json.dumps(
        {
            "schema": _CLOUD_SESSION_SCHEMA,
            "device_id": device_id,
            "email": email,
            "cloud_url": cloud_url,
            "verified_at": verified_at,
            "entitlement": entitlement,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(f"studio-ai-device-bind:{device_id}:".encode("utf-8") + canonical).hexdigest()


def _write_private_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".lic-", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.replace(tmp_path, target)
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.chmod(target, 0o600)
    except Exception:
        with contextlib.suppress(OSError):
            tmp_path.unlink(missing_ok=True)
        raise


def _decode_public_key_bytes(raw: object) -> bytes:
    if not isinstance(raw, str) or not raw.strip():
        raise LicenseVerificationError("Public key must be a non-empty string.")
    value = raw.strip()
    if len(value) == 64:
        try:
            decoded = bytes.fromhex(value)
        except ValueError as exc:
            raise LicenseVerificationError("Invalid hex Ed25519 public key.") from exc
        if len(decoded) == 32:
            return decoded
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = value + "=" * (-len(value) % 4)
            decoded = decoder(padded)
            if len(decoded) == 32:
                return decoded
        except (ValueError, binascii.Error):
            continue
    raise LicenseVerificationError("Ed25519 public key must decode to exactly 32 bytes.")


def load_public_keys(path: Path) -> dict[str, bytes]:
    """Load public key mapping ``{kid: key_string}`` from a local JSON file."""
    try:
        raw_text = path.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise LicenseVerificationError(f"Public keys file could not be read: {exc}") from exc
    if not isinstance(payload, dict) or not payload:
        raise LicenseVerificationError("Public keys JSON must be a non-empty object.")
    result: dict[str, bytes] = {}
    for key_id, raw_key in payload.items():
        if not isinstance(key_id, str) or not _KEY_ID_PATTERN.fullmatch(key_id):
            raise LicenseVerificationError(f"Invalid public key identifier: {key_id!r}")
        result[key_id] = _decode_public_key_bytes(raw_key)
    return result


def get_or_create_device_id(license_dir: Path | None = None) -> str:
    """Return a persistent local device identifier without touching media paths."""
    root = (license_dir or default_license_dir()).resolve()
    device_file = root / "device_id.txt"
    if device_file.is_file():
        existing = device_file.read_text(encoding="utf-8").strip()
        if _DEVICE_ID_PATTERN.fullmatch(existing):
            return existing
    root.mkdir(parents=True, exist_ok=True)
    generated = f"ai-editor-{uuid.uuid4().hex[:16]}"
    device_file.write_text(generated + "\n", encoding="utf-8")
    return generated


def _post_cloud_json(
    url: str,
    body: dict[str, Any],
    *,
    timeout: float = 12.0,
) -> dict[str, Any]:
    encoded = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "StudioAI-Desktop/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            raw = resp.read(_MAX_CLOUD_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        err_body = b""
        with contextlib.suppress(OSError):
            err_body = exc.read(_MAX_CLOUD_RESPONSE_BYTES)
        detail = f"Server HTTP {exc.code}"
        try:
            parsed_err = json.loads(err_body.decode("utf-8"))
            if isinstance(parsed_err, dict) and isinstance(parsed_err.get("error"), str):
                detail = parsed_err["error"]
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
        raise LicenseVerificationError(detail) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise LicenseVerificationError(f"Bulut server bilan aloqa xatosi: {exc}") from exc

    if len(raw) > _MAX_CLOUD_RESPONSE_BYTES:
        raise LicenseVerificationError("Server javobi ruxsat etilgan hajmdan katta.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LicenseVerificationError("Server noto'g'ri JSON qaytardi.") from exc
    if not isinstance(data, dict):
        raise LicenseVerificationError("Server javobi kutilgan formatda emas.")
    return data


def _normalize_cloud_entitlement(raw: object) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise LicenseVerificationError("Server obuna ma'lumotlari topilmadi.")
    plan = raw.get("plan")
    if not isinstance(plan, str) or plan not in _VALID_PLANS:
        raise LicenseVerificationError("Noma'lum obuna rejasi.")
    expires_at = raw.get("expiresAt")
    if not isinstance(expires_at, int) or expires_at <= 0:
        raise LicenseVerificationError("Obuna tugash vaqti noto'g'ri.")
    max_slots_raw = raw.get("maxSlots", BASE_FEATURE_SLOTS)
    max_slots = (
        max(BASE_FEATURE_SLOTS, min(MAX_FEATURE_SLOTS, int(max_slots_raw)))
        if isinstance(max_slots_raw, int)
        else BASE_FEATURE_SLOTS
    )
    raw_features = raw.get("selectedFeatures", [])
    features: list[str] = []
    if isinstance(raw_features, list):
        for item in raw_features:
            if isinstance(item, str) and item.strip() and item.strip() not in features:
                features.append(item.strip())
    credits_raw = raw.get("aiCreditsRemaining", 0)
    credits = max(0, credits_raw) if isinstance(credits_raw, int) else 0
    carryover = bool(raw.get("aiCreditsCarryover", True))
    sub_id = str(raw.get("subscriptionId", ""))[:80]
    grace_days_raw = raw.get("offlineGraceDays", 3)
    grace_days = max(0, min(7, grace_days_raw)) if isinstance(grace_days_raw, int) else 3
    return {
        "subscriptionId": sub_id,
        "plan": plan,
        "expiresAt": expires_at,
        "maxSlots": max_slots,
        "selectedFeatures": features[:max_slots],
        "aiCreditsRemaining": credits,
        "aiCreditsCarryover": carryover,
        "offlineGraceDays": grace_days,
    }


def _decision_from_cloud_session(
    entitlement: dict[str, Any],
    *,
    email: str,
    verified_at: int,
    online_verified: bool,
    now: int | None = None,
) -> LicenseDecision:
    plan: LicensePlan = entitlement["plan"]
    expires_at: int = entitlement["expiresAt"]
    features = tuple(entitlement["selectedFeatures"])
    max_slots: int = entitlement["maxSlots"]
    credits: int = entitlement["aiCreditsRemaining"]
    carryover: bool = entitlement["aiCreditsCarryover"]
    current_time = int(time.time()) if now is None else now

    if not online_verified and current_time < verified_at - 300:
        return LicenseDecision(
            state="invalid",
            reason="system_clock_before_verification",
            plan=plan,
            expires_at=expires_at,
            account_email=email,
        )

    if current_time >= expires_at:
        grace_seconds = (
            min(OFFLINE_PAID_GRACE_SECONDS, int(entitlement.get("offlineGraceDays", 3)) * 86400)
            if plan in {"monthly", "yearly", "owner"}
            else 0
        )
        if not online_verified and grace_seconds > 0 and current_time < expires_at + grace_seconds:
            return LicenseDecision(
                state="active",
                reason="offline_grace_period",
                plan=plan,
                expires_at=expires_at,
                online_verified=False,
                can_start_jobs=True,
                can_export=True,
                features=features,
                max_slots=max_slots,
                ai_credits_remaining=credits,
                ai_credits_carryover=carryover,
                account_email=email,
            )
        return LicenseDecision(
            state="expired",
            reason="subscription_expired",
            plan=plan,
            expires_at=expires_at,
            online_verified=online_verified,
            features=features,
            max_slots=max_slots,
            ai_credits_remaining=credits,
            ai_credits_carryover=carryover,
            account_email=email,
        )

    return LicenseDecision(
        state="active",
        reason="cloud_active" if online_verified else "cloud_offline_valid",
        plan=plan,
        expires_at=expires_at,
        online_verified=online_verified,
        can_start_jobs=True,
        can_export=True,
        features=features,
        max_slots=max_slots,
        ai_credits_remaining=credits,
        ai_credits_carryover=carryover,
        account_email=email,
    )


def _evaluate_cloud_session(
    root: Path,
    device_id: str,
    *,
    now: int | None = None,
) -> LicenseDecision | None:
    session_file = root / _CLOUD_SESSION_FILENAME
    if not session_file.is_file():
        return None
    try:
        if session_file.is_symlink() or session_file.stat().st_size > _MAX_CLOUD_RESPONSE_BYTES:
            return LicenseDecision(state="invalid", reason="invalid_cloud_session")
        record = json.loads(session_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return LicenseDecision(state="invalid", reason="invalid_cloud_session")

    if not isinstance(record, dict) or record.get("schema") != _CLOUD_SESSION_SCHEMA:
        return LicenseDecision(state="invalid", reason="invalid_cloud_session")

    stored_device = record.get("device_id")
    email = record.get("email")
    cloud_url = record.get("cloud_url")
    verified_at = record.get("verified_at")
    stored_tag = record.get("integrity")
    if (
        not isinstance(stored_device, str)
        or not isinstance(email, str)
        or not email.strip()
        or not isinstance(cloud_url, str)
        or not isinstance(verified_at, int)
        or verified_at <= 0
        or not isinstance(stored_tag, str)
    ):
        return LicenseDecision(state="invalid", reason="invalid_cloud_session")

    if stored_device != device_id:
        return LicenseDecision(
            state="device_mismatch",
            reason="token_bound_to_another_device",
            account_email=email,
        )

    try:
        entitlement = _normalize_cloud_entitlement(record.get("entitlement"))
    except LicenseVerificationError:
        return LicenseDecision(state="invalid", reason="invalid_cloud_session")

    expected_tag = _session_integrity_tag(
        device_id=stored_device,
        email=email,
        cloud_url=cloud_url,
        verified_at=verified_at,
        entitlement=entitlement,
    )
    if not hmac.compare_digest(stored_tag, expected_tag):
        return LicenseDecision(
            state="invalid",
            reason="cloud_session_tampered",
            account_email=email,
        )

    return _decision_from_cloud_session(
        entitlement,
        email=email,
        verified_at=verified_at,
        online_verified=False,
        now=now,
    )


def activate_cloud_license(
    email: str,
    activation_key: str,
    *,
    cloud_url: str | None = None,
    license_dir: Path | None = None,
    device_id: str | None = None,
    device_name: str | None = None,
    timeout: float = 12.0,
) -> LicenseDecision:
    """Activate this workstation against the Studio AI cloud server.

    Stores only the verified entitlement snapshot bound to ``device_id``; the raw
    activation key is never written to disk.
    """
    clean_email = email.strip().lower()
    clean_key = activation_key.strip()
    if not clean_email or "@" not in clean_email:
        raise ValueError("To'g'ri email manzilini kiriting.")
    if len(clean_key) < 6:
        raise ValueError("Aktivatsiya kalitini to'liq kiriting.")
    base_url = _validate_cloud_url(cloud_url)
    root = (license_dir or default_license_dir()).resolve()
    resolved_device = device_id or get_or_create_device_id(root)
    resolved_name = (device_name or socket.gethostname() or "Windows Workstation").strip()[:100]

    response = _post_cloud_json(
        f"{base_url}/api/studio/desktop/activate",
        {
            "email": clean_email,
            "activationKey": clean_key,
            "deviceId": resolved_device,
            "deviceName": resolved_name,
        },
        timeout=timeout,
    )
    if response.get("active") is not True:
        reason = str(response.get("reason") or "activation_rejected")
        return LicenseDecision(state="invalid", reason=reason, account_email=clean_email)

    entitlement = _normalize_cloud_entitlement(response.get("entitlement"))
    device_meta = response.get("device")
    verified_at = (
        int(device_meta["verifiedAt"])
        if isinstance(device_meta, dict) and isinstance(device_meta.get("verifiedAt"), int)
        else int(time.time())
    )
    account_meta = response.get("account")
    resolved_email = (
        str(account_meta["email"]).strip().lower()
        if isinstance(account_meta, dict) and isinstance(account_meta.get("email"), str)
        else clean_email
    )
    decision = _decision_from_cloud_session(
        entitlement,
        email=resolved_email,
        verified_at=verified_at,
        online_verified=True,
    )
    if decision.state != "active":
        return decision

    session_payload = {
        "schema": _CLOUD_SESSION_SCHEMA,
        "email": resolved_email,
        "cloud_url": base_url,
        "device_id": resolved_device,
        "device_name": resolved_name,
        "verified_at": verified_at,
        "entitlement": entitlement,
        "integrity": _session_integrity_tag(
            device_id=resolved_device,
            email=resolved_email,
            cloud_url=base_url,
            verified_at=verified_at,
            entitlement=entitlement,
        ),
    }
    _write_private_json(root / _CLOUD_SESSION_FILENAME, session_payload)
    return decision


def refresh_cloud_license(
    email: str,
    activation_key: str,
    *,
    cloud_url: str | None = None,
    license_dir: Path | None = None,
    device_id: str | None = None,
    timeout: float = 12.0,
) -> LicenseDecision:
    """Re-verify the local workstation entitlement with the Studio AI cloud server."""
    clean_email = email.strip().lower()
    clean_key = activation_key.strip()
    if not clean_email or not clean_key:
        raise ValueError("Email va aktivatsiya kaliti kiritilishi shart.")
    base_url = _validate_cloud_url(cloud_url)
    root = (license_dir or default_license_dir()).resolve()
    resolved_device = device_id or get_or_create_device_id(root)

    response = _post_cloud_json(
        f"{base_url}/api/studio/desktop/status",
        {
            "email": clean_email,
            "activationKey": clean_key,
            "deviceId": resolved_device,
        },
        timeout=timeout,
    )
    if response.get("active") is not True:
        clear_cloud_license(root)
        reason = str(response.get("reason") or "subscription_inactive")
        state = "expired" if reason == "subscription_expired" else "invalid"
        return LicenseDecision(
            state=state,
            reason=reason,
            online_verified=True,
            account_email=clean_email,
        )

    entitlement = _normalize_cloud_entitlement(response.get("entitlement"))
    verified_at = (
        int(response["verifiedAt"])
        if isinstance(response.get("verifiedAt"), int)
        else int(time.time())
    )
    device_name = (socket.gethostname() or "Windows Workstation").strip()[:100]
    session_payload = {
        "schema": _CLOUD_SESSION_SCHEMA,
        "email": clean_email,
        "cloud_url": base_url,
        "device_id": resolved_device,
        "device_name": device_name,
        "verified_at": verified_at,
        "entitlement": entitlement,
        "integrity": _session_integrity_tag(
            device_id=resolved_device,
            email=clean_email,
            cloud_url=base_url,
            verified_at=verified_at,
            entitlement=entitlement,
        ),
    }
    _write_private_json(root / _CLOUD_SESSION_FILENAME, session_payload)
    return _decision_from_cloud_session(
        entitlement,
        email=clean_email,
        verified_at=verified_at,
        online_verified=True,
    )


def clear_cloud_license(license_dir: Path | None = None) -> None:
    """Remove the cached cloud activation snapshot from the local workstation."""
    root = (license_dir or default_license_dir()).resolve()
    session_file = root / _CLOUD_SESSION_FILENAME
    with contextlib.suppress(OSError):
        session_file.unlink(missing_ok=True)


def evaluate_local_license(
    *,
    license_dir: Path | None = None,
    token_path: Path | None = None,
    public_keys_path: Path | None = None,
    device_id: str | None = None,
) -> LicenseDecision:
    """Evaluate local Ed25519 signed license (preferred) or verified cloud session."""
    root = (license_dir or default_license_dir()).resolve()
    resolved_token = token_path or (root / "license.json")
    resolved_keys = public_keys_path or (root / "public_keys.json")
    if not resolved_token.is_file():
        if token_path is None and public_keys_path is None:
            resolved_device = device_id or get_or_create_device_id(root)
            cloud_decision = _evaluate_cloud_session(root, resolved_device)
            if cloud_decision is not None:
                return cloud_decision
        return LicenseDecision(state="not_activated", reason="activation_required")
    if not resolved_keys.is_file():
        return LicenseDecision(state="invalid", reason="missing_public_keys")
    try:
        token_text = resolved_token.read_text(encoding="utf-8")
        public_keys = load_public_keys(resolved_keys)
        verifier = LicenseVerifier(public_keys)
    except (OSError, LicenseVerificationError, ValueError):
        return LicenseDecision(state="invalid", reason="invalid_or_untrusted_token")
    resolved_device = device_id or get_or_create_device_id(root)
    return verifier.evaluate(token_text, device_id=resolved_device)


def install_local_license(
    token_path: Path,
    *,
    public_keys_path: Path,
    license_dir: Path | None = None,
    device_id: str | None = None,
) -> LicenseDecision:
    """Verify a signed entitlement file and store it locally only if active."""
    root = (license_dir or default_license_dir()).resolve()
    resolved_device = device_id or get_or_create_device_id(root)
    token_text = token_path.read_text(encoding="utf-8")
    public_keys = load_public_keys(public_keys_path)
    verifier = LicenseVerifier(public_keys)
    decision = verifier.evaluate(token_text, device_id=resolved_device)
    if decision.state != "active":
        return decision
    root.mkdir(parents=True, exist_ok=True)
    (root / "public_keys.json").write_text(
        public_keys_path.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (root / "license.json").write_text(token_text, encoding="utf-8")
    return decision


__all__ = [
    "DEFAULT_CLOUD_URL",
    "activate_cloud_license",
    "clear_cloud_license",
    "default_license_dir",
    "evaluate_local_license",
    "get_or_create_device_id",
    "install_local_license",
    "load_public_keys",
    "refresh_cloud_license",
]
