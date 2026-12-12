"""Stdlib-only structural & runtime verification harness for Studio AI 1.0 ecosystem."""

from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import importlib.util
import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_WEB_PAGES = (
    "web/src/app/page.tsx",
    "web/src/app/products/page.tsx",
    "web/src/app/pricing/page.tsx",
    "web/src/app/auth/page.tsx",
    "web/src/app/cabinet/page.tsx",
    "web/src/app/cabinet/licenses/page.tsx",
    "web/src/app/cabinet/devices/page.tsx",
    "web/src/app/downloads/page.tsx",
    "web/src/app/support/page.tsx",
    "web/src/app/workspace/page.tsx",
    "web/src/app/admin/owner/page.tsx",
    "web/src/app/admin/staff/page.tsx",
)

REQUIRED_ECOSYSTEM_FILES = (
    "configs/creative_profiles.yaml",
    "src/wedding_editor/core/creative_memory.py",
    "src/wedding_editor/core/model_router.py",
    "src/wedding_editor/analysis/edit_preservation.py",
    "cloud/app/main.py",
    "cloud/app/payments.py",
    "cloud/app/db.py",
    "cloud/sql/001_initial.sql",
    "cloud/Dockerfile",
    "cloud/.env.example",
    "cloud/tests/test_cloud_api.py",
    "web/Dockerfile",
    "web/.env.example",
    "docker-compose.yml",
    "installer/studio_ai.spec",
    "installer/studio_ai_setup.iss",
    "installer/build_release.ps1",
    "installer/install_cep_panel.ps1",
    "installer/generate_secrets.py",
    "RUN_ALL_CHECKS.ps1",
    ".github/workflows/ci.yml",
)

EXPECTED_PROFILE_TYPES = (
    "wedding",
    "commercial",
    "product",
    "social",
    "automotive",
    "motion",
    "event",
    "custom",
)


def _load_premiere_bridge_module():
    bridge_path = ROOT / "src" / "wedding_editor" / "premiere_bridge.py"
    spec = importlib.util.spec_from_file_location("premiere_bridge_standalone", bridge_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def verify_profiles_yaml() -> None:
    text = (ROOT / "configs" / "creative_profiles.yaml").read_text(encoding="utf-8")
    for ptype in EXPECTED_PROFILE_TYPES:
        token = f"project_type: {ptype}"
        if token not in text:
            raise AssertionError(f"Missing creative profile type in YAML: {token}")


def verify_files_and_python_syntax() -> int:
    for rel in REQUIRED_WEB_PAGES + REQUIRED_ECOSYSTEM_FILES:
        target = ROOT / rel
        if not target.is_file():
            raise AssertionError(f"Missing required ecosystem file: {rel}")

    py_count = 0
    for directory in ("src", "backend", "cloud", "tests", "tools", "installer"):
        base = ROOT / directory
        if not base.is_dir():
            continue
        for py_file in sorted(base.rglob("*.py")):
            source = py_file.read_text(encoding="utf-8-sig")
            ast.parse(source, filename=str(py_file))
            py_count += 1
    return py_count


def verify_bridge_runtime() -> None:
    pb = _load_premiere_bridge_module()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        output_root = tmp_path / "output"
        bridge_dir = tmp_path / "bridge"
        output_root.mkdir()

        bridge = pb.PremiereBridge(output_root, bridge_dir=bridge_dir)
        initial_token = bridge.token
        reloaded = pb.PremiereBridge(output_root, bridge_dir=bridge_dir)
        assert reloaded.token == initial_token, "Pairing token did not persist across restart"

        host, port = bridge.start(port=0)
        try:
            url = f"http://{host}:{port}"
            auth_headers = {"Authorization": f"Bearer {bridge.token}"}
            health_req = urllib.request.Request(f"{url}/health", headers=auth_headers)
            with urllib.request.urlopen(health_req, timeout=3) as resp:
                assert resp.status == 200

            snapshot_payload = json.dumps(
                {
                    "sequence_name": "E2E Sequence",
                    "tracks": [
                        {
                            "media_type": "VIDEO",
                            "index": 1,
                            "clips": [
                                {
                                    "name": "clip1.mp4",
                                    "media_path": "clip1.mp4",
                                    "start_seconds": 0.0,
                                    "end_seconds": 3.0,
                                }
                            ],
                        }
                    ],
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{url}/sequence-snapshot",
                data=snapshot_payload,
                headers={
                    **auth_headers,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as resp:
                assert resp.status == 200

            req_get = urllib.request.Request(
                f"{url}/sequence-snapshot",
                headers=auth_headers,
                method="GET",
            )
            with urllib.request.urlopen(req_get, timeout=3) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                assert body["snapshot"]["sequence_name"] == "E2E Sequence"
        finally:
            bridge.stop()


def verify_payments_runtime() -> None:
    pay_path = ROOT / "cloud" / "app" / "payments.py"
    spec = importlib.util.spec_from_file_location("studio_ai_payments_standalone", pay_path)
    assert spec is not None and spec.loader is not None
    pay = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pay)

    # Click prepare (action=0) and complete (action=1)
    sign_time = "2026-12-11 12:00:00"
    prep_sig = hashlib.md5(f"9910sec_keyacc12400000{sign_time}".encode()).hexdigest()
    assert pay.verify_click_signature(
        click_trans_id="99",
        service_id="10",
        secret_key="sec_key",
        merchant_trans_id="acc1",
        amount="240000",
        action="0",
        sign_time=sign_time,
        supplied_sign=prep_sig,
    )
    assert not pay.verify_click_signature(
        click_trans_id="99",
        service_id="10",
        secret_key="",
        merchant_trans_id="acc1",
        amount="240000",
        action="0",
        sign_time=sign_time,
        supplied_sign=prep_sig,
    )
    comp_sig = hashlib.md5(f"9910sec_keyacc15552400001{sign_time}".encode()).hexdigest()
    assert pay.verify_click_signature(
        click_trans_id="99",
        service_id="10",
        secret_key="sec_key",
        merchant_trans_id="acc1",
        merchant_prepare_id="555",
        amount="240000",
        action="1",
        sign_time=sign_time,
        supplied_sign=comp_sig,
    )

    # Payme Basic auth
    creds = base64.b64encode(b"Paycom:secret_payme").decode("ascii")
    assert pay.verify_payme_basic_auth(f"Basic {creds}", "secret_payme")
    assert not pay.verify_payme_basic_auth(f"Basic {creds}", "wrong_key")
    assert not pay.verify_payme_basic_auth(None, "secret_payme")

    # Stripe timestamped HMAC + replay guard
    now = int(time.time())
    payload = b'{"id":"evt_1","type":"checkout.session.completed"}'
    good_v1 = hmac.new(b"whsec_1", f"{now}.".encode() + payload, hashlib.sha256).hexdigest()
    assert pay.verify_stripe_signature(payload, f"t={now},v1={good_v1}", "whsec_1", now=now)
    expired_ts = now - 600
    old_v1 = hmac.new(b"whsec_1", f"{expired_ts}.".encode() + payload, hashlib.sha256).hexdigest()
    assert not pay.verify_stripe_signature(
        payload, f"t={expired_ts},v1={old_v1}", "whsec_1", now=now
    )

    summary = pay.build_providers_summary(
        click_service_id="10",
        click_merchant_id="20",
        click_secret_key="sec",
        payme_merchant_id="",
        payme_merchant_key="",
        stripe_webhook_secret="whsec_1",
        yearly_price_usd=19,
        addon_pack_price_usd=9,
    )
    status_map = {item["id"]: item["configured"] for item in summary["providers"]}
    assert status_map == {"click": True, "payme": False, "stripe": True}


def main() -> int:
    verify_profiles_yaml()
    py_count = verify_files_and_python_syntax()
    verify_bridge_runtime()
    verify_payments_runtime()
    print(
        f"OK: Studio AI 1.0 synthetic verification passed "
        f"({py_count} Python files, bridge loopback, Click/Payme/Stripe)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
