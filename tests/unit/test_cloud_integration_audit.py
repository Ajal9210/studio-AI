"""Issue #4 regression audit: Cloud API <-> Web <-> Desktop integration.

Bu fayl faqat statik tahlil, sintetik qiymatlar va mock'langan tarmoq bilan
ishlaydi. Real media, Premiere, to'lov yoki production server ishlatilmaydi.

Testlar uch turga bo'lingan:

* PASS testlar - hozir to'g'ri ishlayotgan himoya.
* ``xfail(strict=True)`` testlar - aniqlangan nuqson. Ular hozir yiqiladi va
  tuzatish kiritilganda XPASS bo'lib, diqqatni tortadi.
* Statik kontrakt testlari - web/API manba kodidagi kelishuvni tekshiradi.

Batafsil dalillar: docs/cloud-integration-audit-issue-4.md
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from wedding_editor.cloud import session
from wedding_editor.cloud.connector import CloudConfig, CloudConnector, CloudConnectorError

REPO_ROOT = Path(__file__).resolve().parents[2]
CLOUD_API = REPO_ROOT / "cloud-api"
WEB_SRC = REPO_ROOT / "web" / "src"

TASKS_MODULE = CLOUD_API / "app" / "api" / "tasks.py"
AUTH_MODULE = CLOUD_API / "app" / "api" / "auth.py"
RATELIMIT_MODULE = CLOUD_API / "app" / "core" / "ratelimit.py"
LICENSES_MODULE = CLOUD_API / "app" / "api" / "licenses.py"
MAIN_MODULE = CLOUD_API / "app" / "main.py"
DEVICES_MODULE = CLOUD_API / "app" / "api" / "devices.py"
NEXT_CONFIG = REPO_ROOT / "web" / "next.config.ts"
WEB_ACCOUNT_PAGE = WEB_SRC / "app" / "account" / "page.tsx"
WEB_DEVICES_PAGE = WEB_SRC / "app" / "devices" / "page.tsx"

# Windows UNC: ikkita leading backslash.
UNC_SHARE = "\\\\server\\share\\clip.mp4"
FILE_URI = "file:///C:/Media/clip.mp4"


# ---------------------------------------------------------------------------
# Yordamchilar
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    assert path.is_file(), f"Kutilgan fayl topilmadi: {path}"
    return path.read_text(encoding="utf-8")


def _function_source(path: Path, name: str) -> str:
    """Fayldan bitta funksiya manbasini AST orqali ajratib oladi."""
    source = _read(path)
    tree = ast.parse(source)
    node = next(
        (
            item
            for item in ast.walk(tree)
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name
        ),
        None,
    )
    assert node is not None, f"{path.name}: {name}() topilmadi"
    segment = ast.get_source_segment(source, node)
    assert segment, f"{path.name}: {name}() manbasi ajratilmadi"
    return segment


def _module_constant(path: Path, name: str):
    """Modul darajasidagi sof literal konstantani o'qiydi (importsiz)."""
    tree = ast.parse(_read(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id == name:
                return ast.literal_eval(node.value)
    raise AssertionError(f"{path.name}: {name} literal topilmadi")


def _module_regex(path: Path, name: str) -> re.Pattern[str]:
    """Modul darajasidagi `re.compile(...)` konstantasini importsiz qayta quradi."""
    tree = ast.parse(_read(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if (
                isinstance(target, ast.Name)
                and target.id == name
                and isinstance(node.value, ast.Call)
            ):
                flags = re.IGNORECASE if "IGNORECASE" in ast.unparse(node.value) else 0
                return re.compile(ast.literal_eval(node.value.args[0]), flags)
    raise AssertionError(f"{path.name}: {name} regex topilmadi")


def _load_server_metadata_validator():
    """`_validate_metadata` ni FastAPI/SQLAlchemy importsiz ishga tushirish.

    Cloud API dependency'lari o'rnatilmagan muhitda ham server tomonidagi
    filtrlash mantiqini tekshirish uchun funksiyalar AST orqali ajratiladi.
    """
    source = _read(TASKS_MODULE)
    tree = ast.parse(source)
    wanted = ("_validate_metadata", "_normalize_metadata_key", "_is_forbidden_metadata_key")
    nodes = [
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    found = {node.name for node in nodes}
    assert found == set(wanted), f"tasks.py: kutilgan funksiyalar topilmadi: {found}"
    namespace = {
        "re": re,
        "LOCAL_PATH": _module_regex(TASKS_MODULE, "LOCAL_PATH"),
        "FORBIDDEN_OPTION_KEYS": _module_constant(TASKS_MODULE, "FORBIDDEN_OPTION_KEYS"),
        "SENSITIVE_KEY_SUFFIXES": _module_constant(TASKS_MODULE, "SENSITIVE_KEY_SUFFIXES"),
    }
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module, str(TASKS_MODULE), "exec"), namespace)
    return namespace["_validate_metadata"]


# ---------------------------------------------------------------------------
# 1. Desktop connector: mavjud himoya ishlaydi (PASS)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "key",
    ["file_path", "media_path", "source_path", "local_path", "file_name", "project_file"],
)
def test_connector_blocks_snake_case_file_keys(key: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({key: "clip.mp4"})


@pytest.mark.parametrize(
    "value",
    ["C:\\Media\\clip.mp4", "D:/Archive/clip.mov", "/Users/alice/clip.mp4"],
)
def test_connector_blocks_absolute_local_paths(value: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"note": value})


def test_connector_allows_plain_creative_metadata():
    payload = {
        "summary": "Wedding highlights, warm tone",
        "scene_count": 12,
        "confidence": 0.82,
        "approved": True,
        "tags": ["ceremony", "dance"],
        "nested": {"detail": "soft key light"},
    }
    assert CloudConnector._metadata_only(payload) == payload


def test_connector_blocks_non_json_values():
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"payload": object()})

    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"payload": b"binary"})  # type: ignore[dict-item]


def test_connector_rejects_deep_nesting():
    value: dict[str, object] = {}
    cursor: dict[str, object] = value
    for _ in range(12):
        child: dict[str, object] = {}
        cursor["n"] = child
        cursor = child
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only(value)


def test_connector_requires_mapping_root():
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only(["clip.mp4"])  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 2. Desktop connector: tuzatilgan bo'shliqlar (F1-F3 regressiya testlari)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", ["filePath", "sourcePath", "Path", "localPath"])
def test_connector_blocks_camel_case_file_keys(key: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({key: "IMG_0042.mov"})


def test_connector_blocks_unc_share_path():
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"note": UNC_SHARE})


def test_connector_blocks_file_uri():
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"note": FILE_URI})


@pytest.mark.parametrize("value", ["./relative/clip.mp4", "../clips/clip.mp4", "~/Videos/clip.mp4"])
def test_connector_blocks_relative_and_home_paths(value: str):
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"note": value})


def test_connector_blocks_generic_media_key_with_filename():
    with pytest.raises(CloudConnectorError):
        CloudConnector._metadata_only({"media": "IMG_0042.mov"})


@pytest.mark.parametrize(
    "value",
    [
        "https://cloud.example.com/api/v1/tasks",
        "http://127.0.0.1:8000/account",
        "profile: wedding",
        "file size is reviewed locally",
    ],
)
def test_connector_allows_web_urls_and_plain_text(value: str):
    assert CloudConnector._metadata_only({"note": value}) == {"note": value}


@pytest.mark.parametrize("key", ["file_size", "source_media_policy", "approval_required"])
def test_connector_allows_safe_compound_keys(key: str):
    assert CloudConnector._metadata_only({key: 1024}) == {key: 1024}


# ---------------------------------------------------------------------------
# 3. CloudConfig: HTTPS siyosati PASS, env parse xatosi nuqson
# ---------------------------------------------------------------------------


def test_config_requires_https_outside_loopback(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUDIO_AI_CLOUD_URL", "http://cloud.example.com")
    monkeypatch.setenv("STUDIO_AI_ACCESS_TOKEN", "synthetic-token")
    with pytest.raises(CloudConnectorError):
        CloudConfig.from_environment().validated_base_url()


def test_config_allows_loopback_http_for_development(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUDIO_AI_CLOUD_URL", "http://127.0.0.1:8000")
    monkeypatch.setenv("STUDIO_AI_ACCESS_TOKEN", "synthetic-token")
    assert CloudConfig.from_environment().validated_base_url() == "http://127.0.0.1:8000"


def test_config_rejects_path_or_credentials_in_base_url():
    for base_url in (
        "https://cloud.example.com/api",
        "https://user:pass@cloud.example.com",
        "https://cloud.example.com?x=1",
    ):
        with pytest.raises(CloudConnectorError):
            CloudConfig(base_url, "synthetic-token").validated_base_url()


def test_config_requires_access_token():
    with pytest.raises(CloudConnectorError):
        CloudConfig("https://cloud.example.com", "").validated_base_url()


def test_config_timeout_bounds():
    with pytest.raises(CloudConnectorError):
        CloudConfig("https://cloud.example.com", "synthetic-token", 0).validated_base_url()
    with pytest.raises(CloudConnectorError):
        CloudConfig("https://cloud.example.com", "synthetic-token", 61).validated_base_url()


@pytest.mark.xfail(
    strict=True,
    reason="connector.py:38 - float() ValueError beradi, CloudConnectorError emas",
)
def test_config_invalid_timeout_env_fails_with_safe_error(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("STUDIO_AI_CLOUD_URL", "https://cloud.example.com")
    monkeypatch.setenv("STUDIO_AI_ACCESS_TOKEN", "synthetic-token")
    monkeypatch.setenv("STUDIO_AI_CLOUD_TIMEOUT", "not-a-number")
    with pytest.raises(CloudConnectorError):
        CloudConfig.from_environment().validated_base_url()


# ---------------------------------------------------------------------------
# 4. Desktop session store (PASS)
# ---------------------------------------------------------------------------


def test_clear_token_is_noop_when_file_missing(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    store.clear_token()
    assert store.load_token() is None


def test_settings_never_persist_secrets(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    store.save_settings(
        {
            "base_url": "https://cloud.example.com",
            "device_id": "studio-0123456789abcdef",
            "access_token": "synthetic-secret-token",
            "password": "synthetic-password",
        }
    )
    raw = store.settings_path.read_text(encoding="utf-8")
    assert "synthetic-secret-token" not in raw
    assert "synthetic-password" not in raw
    assert store.load_settings() == {
        "base_url": "https://cloud.example.com",
        "device_id": "studio-0123456789abcdef",
    }


def test_device_id_is_generated_once_and_stable(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    first = store.load_or_create_device_id()
    second = session.CloudSessionStore(tmp_path).load_or_create_device_id()
    assert first == second
    assert first.startswith("studio-")


def test_device_id_regenerates_when_stored_value_is_invalid(tmp_path: Path):
    store = session.CloudSessionStore(tmp_path)
    store.save_settings({"base_url": "https://cloud.example.com", "device_id": "../bad path"})
    assert store.load_or_create_device_id() != "../bad path"


# ---------------------------------------------------------------------------
# 5. Cloud API: server-side metadata filtri (AST orqali, importsiz)
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def server_validator():
    return _load_server_metadata_validator()


@pytest.mark.parametrize(
    "key",
    ["file_path", "source_path", "file_uri", "relative_path", "directory", "folder_path"],
)
def test_server_blocks_snake_case_relative_keys(server_validator, key: str):
    with pytest.raises(ValueError):
        server_validator({key: "clip.mp4"})


@pytest.mark.parametrize(
    "value",
    ["C:\\Media\\clip.mp4", "D:/Archive/clip.mov", "/Users/alice/clip.mp4", UNC_SHARE],
)
def test_server_blocks_absolute_paths_in_prompt_text(server_validator, value: str):
    with pytest.raises(ValueError):
        server_validator({"prompt": value})


def test_server_accepts_clean_metadata(server_validator):
    payload = {
        "task_type": "creative_plan",
        "profile": "wedding",
        "options": {"source_media_policy": "local_only", "approval_required": True},
    }
    server_validator(payload)  # istisno bo'lmasligi kerak


@pytest.mark.parametrize("key", ["filePath", "sourcePath", "Path", "outputPath"])
def test_server_blocks_camel_case_file_keys(server_validator, key: str):
    with pytest.raises(ValueError):
        server_validator({key: "IMG_0042.mov"})


@pytest.mark.parametrize(
    "value",
    ["file:///C:/Media/clip.mp4", "file://server/share/clip.mp4"],
)
def test_server_blocks_file_uri(server_validator, value: str):
    # `file:` URI, ichidagi `C:/` yoki `//server` — ikkalasi ham pattern'ga tushadi.
    with pytest.raises(ValueError):
        server_validator({"prompt": value})


@pytest.mark.parametrize("value", ["./relative/clip.mp4", "~/Videos/clip.mp4"])
def test_server_blocks_relative_and_home_paths(server_validator, value: str):
    with pytest.raises(ValueError):
        server_validator({"prompt": value})


def test_server_blocks_generic_media_key_with_filename(server_validator):
    with pytest.raises(ValueError):
        server_validator({"options": {"media": "IMG_0042.mov"}})


@pytest.mark.parametrize(
    "value",
    [
        "https://cloud.example.com/api/v1/tasks",
        "http://127.0.0.1:8000/account",
        "profile: wedding",
        "file size is reviewed locally",
    ],
)
def test_server_allows_web_urls_and_plain_text(server_validator, value: str):
    server_validator({"prompt": value})  # istisno bo'lmasligi kerak


@pytest.mark.parametrize("key", ["file_size", "source_media_policy", "approval_required"])
def test_server_allows_safe_compound_keys(server_validator, key: str):
    server_validator({key: 1024})  # istisno bo'lmasligi kerak


# ---------------------------------------------------------------------------
# 6. Cloud API statik kontrakt: mavjud himoya (PASS)
# ---------------------------------------------------------------------------


def test_api_has_no_media_upload_endpoint():
    forbidden = ("UploadFile", "multipart/form-data", "File(...)")
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in (CLOUD_API / "app").rglob("*.py")
        if any(token in path.read_text(encoding="utf-8") for token in forbidden)
    ]
    assert offenders == []


def test_session_cookie_uses_httponly_strict_and_scoped_path():
    source = _function_source(AUTH_MODULE, "_set_session_cookie")
    assert "httponly=True" in source
    assert 'samesite="strict"' in source
    assert 'path="/api/v1"' in source
    assert 'secure=settings.environment == "production"' in source


def test_session_lookup_checks_revocation_and_expiry():
    source = _function_source(AUTH_MODULE, "_current_session")
    assert "revoked_at.is_(None)" in source
    assert "expires_at" in source
    assert "is_active" in source


def test_device_and_task_ids_are_validated_before_request():
    assert CloudConnector._SAFE_DEVICE_ID.fullmatch("studio-0123456789abcdef")
    assert not CloudConnector._SAFE_DEVICE_ID.fullmatch("../../etc/passwd")
    assert CloudConnector._SAFE_TASK_ID.fullmatch("task_2026-11-15")
    assert not CloudConnector._SAFE_TASK_ID.fullmatch("task/../../admin")


def test_task_endpoints_scope_queries_by_user():
    source = _read(TASKS_MODULE)
    tree = ast.parse(source)
    handlers = {
        "get_task": "CloudTask.user_id == user.id",
        "cancel_task": "CloudTask.user_id == user.id",
    }
    for name, expected in handlers.items():
        node = next(
            item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name == name
        )
        assert expected in ast.get_source_segment(source, node) or ""


def test_api_status_enum_matches_connector_expectations():
    source = _read(TASKS_MODULE)
    for status in ("queued", "running", "completed", "failed", "cancelled"):
        assert status in source, f"tasks.py: '{status}' holati kutilgan"


# ---------------------------------------------------------------------------
# 7. Cloud API statik kontrakt: aniqlangan nuqsonlar (xfail)
# ---------------------------------------------------------------------------


def test_api_enforces_rate_limit():
    source = _read(RATELIMIT_MODULE)
    assert "class Limit" in source
    assert "HTTP_429_TOO_MANY_REQUESTS" in source
    assert "Retry-After" in source
    assert "class _SlidingWindowStore" in source


def test_rate_limits_are_wired_into_sensitive_routes():
    auth = _read(AUTH_MODULE)
    for scope in ("auth.login", "auth.desktop_login"):
        assert f'ratelimit.check("{scope}"' in auth
        assert f'ratelimit.record("{scope}"' in auth
        assert f'ratelimit.clear("{scope}"' in auth
    devices = _read(DEVICES_MODULE)
    assert 'ratelimit.limiter("devices.register"' in devices
    assert 'ratelimit.limiter("devices.heartbeat"' in devices
    assert 'ratelimit.limiter("tasks.create"' in _read(TASKS_MODULE)


@pytest.mark.xfail(
    strict=True,
    reason="tasks.py:281-287 - terminal holatda ham cancel 200 + cancel_requested: True",
)
def test_cancel_rejects_terminal_task_state():
    source = _function_source(TASKS_MODULE, "cancel_task")
    assert "409" in source, "Terminal holat uchun 409 guard yo'q"
    assert 'cancel_requested": False' in source or '"cancel_requested": False' in source


@pytest.mark.xfail(
    strict=True,
    reason="licenses.py:19-27,47-54 - GET /licenses/me DB'ga yozadi",
)
def test_get_license_does_not_mutate_database():
    source = _function_source(LICENSES_MODULE, "_account_subscription")
    assert "db.add(" not in source
    assert "db.commit(" not in source


@pytest.mark.xfail(
    strict=True,
    reason="main.py:33-40 - production DATABASE_URL startup'da tekshirilmaydi",
)
def test_startup_validates_production_database_url():
    source = _function_source(MAIN_MODULE, "startup")
    assert "DATABASE_URL" in source


@pytest.mark.xfail(
    strict=True,
    reason="auth.py:174-175 - 'production'dan boshqa HAR QANDAY muhitda dev token qaytadi",
)
def test_verification_token_only_in_explicit_development():
    source = _function_source(AUTH_MODULE, "register")
    assert '!= "production"' not in source
    assert '== "development"' in source


@pytest.mark.xfail(
    strict=True,
    reason="devices.py:49-106 - qurilmani bekor qilish (revoke) endpoint'i yo'q",
)
def test_device_revocation_endpoint_exists():
    source = _read(DEVICES_MODULE)
    assert "revoke" in source.lower(), "Qurilmani bekor qilish imkoniyati yo'q"


@pytest.mark.xfail(
    strict=True,
    reason="auth.py:198-210 - email_verified_at login'da majburlanmaydi",
)
def test_login_requires_verified_email_when_verification_required():
    source = _function_source(AUTH_MODULE, "login")
    assert "user.email_verified_at is None" in source, (
        "Tasdiqlanmagan email bilan login bloklanmaydi"
    )


# ---------------------------------------------------------------------------
# 8. Web statik kontrakt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("page", [WEB_ACCOUNT_PAGE, WEB_DEVICES_PAGE])
def test_web_api_helper_sends_credentials(page: Path):
    source = _read(page)
    assert 'credentials: "include"' in source


@pytest.mark.parametrize("page", [WEB_ACCOUNT_PAGE, WEB_DEVICES_PAGE])
def test_web_never_sends_local_file_metadata(page: Path):
    source = _read(page)
    for token in ("file_path", "source_path", "absolutePath", "fileName", "filePath"):
        assert token not in source, f"{page.name}: '{token}' yuboriladi"


def test_web_does_not_store_auth_token_in_browser_storage():
    pattern = re.compile(
        r"(?:localStorage|sessionStorage)\s*\.\s*\w+\s*\([^)\n]*(?:token|session|auth)",
        re.IGNORECASE,
    )
    offenders = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in WEB_SRC.rglob("*.ts*")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_web_task_payload_uses_only_metadata_fields():
    source = _read(WEB_DEVICES_PAGE)
    body = source.split("body: JSON.stringify({", 1)[1].split("})", 1)[0]
    allowed = {
        "task_type",
        "profile",
        "prompt",
        "device_id",
        "options",
        "source_media_policy",
        "approval_required",
    }
    keys = set(re.findall(r"(\w+)\s*:", body))
    assert keys <= allowed, f"Kutilmagan maydonlar: {sorted(keys - allowed)}"


@pytest.mark.xfail(
    strict=True,
    reason="web/next.config.ts - proxy yo'q; SameSite=Strict cookie cross-origin yuborilmaydi",
)
def test_web_serves_api_from_same_origin():
    config = _read(NEXT_CONFIG)
    assert "rewrites" in config, "same-origin API proxy sozlanmagan"


@pytest.mark.xfail(
    strict=True,
    reason="account/devices sahifalari 127.0.0.1:8000 ga murojaat qiladi, web esa localhost:3000",
)
def test_web_default_api_origin_matches_page_origin_policy():
    source = _read(WEB_ACCOUNT_PAGE)
    assert 'NEXT_PUBLIC_VANTA_API_URL || "http://127.0.0.1:8000"' not in source
