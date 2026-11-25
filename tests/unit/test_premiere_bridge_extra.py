"""``premiere_bridge`` uchun qo'shimcha xato-yo'l va HTTP-marshrut testlari.

Mavjud ``test_premiere_bridge.py`` ni **to'ldiradi**. Hamma narsa sintetik:
bridge faqat 127.0.0.1 loopback'da, vaqtincha papkada ishlaydi; Premiere
ishga tushirilmaydi va hech qanday haqiqiy loyiha fayli ochilmaydi.
"""

from __future__ import annotations

import json
import queue
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from wedding_editor.premiere_bridge import PremiereBridge, PremiereBridgeError

_TOKEN = "synthetic-token"


def _xml(root: Path, name: str = "premiere_import.xml") -> Path:
    path = root / name
    path.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><name>Test</name></sequence></xmeml>',
        encoding="utf-8",
    )
    return path


def _call(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    token: str | None = _TOKEN,
    json_body: Any = None,
    raw_body: bytes | None = None,
    content_type: str = "application/json",
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    url = f"http://{host}:{port}{path}"
    request_headers = dict(headers or {})
    if token is not None:
        request_headers["Authorization"] = f"Bearer {token}"
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        request_headers.setdefault("Content-Type", content_type)
    elif raw_body is not None:
        data = raw_body
        request_headers.setdefault("Content-Type", content_type)
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            body = response.read()
            return response.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, (json.loads(body) if body else None)


# --- 32: output ildizi mavjud papka bo'lishi shart -------------------------


def test_bridge_requires_existing_output_directory(tmp_path: Path) -> None:
    target = tmp_path / "not-a-dir.txt"
    target.write_text("x", encoding="utf-8")

    with pytest.raises(PremiereBridgeError, match="existing directory"):
        PremiereBridge(target)


# --- 57-58: bo'sh navbatdan olish ------------------------------------------


def test_take_next_command_returns_none_on_empty_queue(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)

    assert bridge._take_next_command() is None


# --- 96-97: loopback bo'lmagan klient rad etiladi --------------------------


def test_handler_rejects_non_loopback_client(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    handler_cls = bridge._new_handler()
    handler = handler_cls.__new__(handler_cls)
    handler.client_address = ("203.0.113.9", 5555)  # type: ignore[assignment]
    handler.headers = {}  # type: ignore[assignment]
    sent: list[tuple[int, dict[str, Any]]] = []
    handler._send = lambda status, payload: sent.append((status, payload))  # type: ignore[method-assign]

    assert handler._preflight_checks() is False
    assert sent == [(403, {"error": "loopback_only"})]


# --- 113, 115-116: OPTIONS preflight qoidalari -----------------------------


def test_http_options_requires_null_origin(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token=_TOKEN)
    host, port = bridge.start(port=0)
    try:
        # Origin yo'q -> preflight o'tadi, lekin do_OPTIONS "null" talab qiladi.
        status, payload = _call(host, port, "OPTIONS", "/health")
        assert status == 403
        assert payload == {"error": "preflight_origin_required"}

        # Dushman origin -> preflight rad etadi (113-qator).
        status, payload = _call(
            host, port, "OPTIONS", "/health", headers={"Origin": "https://evil.example"}
        )
        assert status == 403
        assert payload == {"error": "origin_not_allowed"}

        # "null" origin -> 204.
        status, payload = _call(host, port, "OPTIONS", "/health", headers={"Origin": "null"})
        assert status == 204
        assert payload is None
    finally:
        bridge.stop()


# --- 133-144: GET marshrutlari va command oqimi ----------------------------


def test_http_get_routes_and_command_flow(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source, token=_TOKEN)
    host, port = bridge.start(port=0)
    try:
        status, payload = _call(host, port, "GET", "/next")
        assert status == 200
        assert payload == {"command": None}

        # Import direct yo'l bilan o'tmaydi.
        status, payload = _call(host, port, "POST", "/command", json_body={"path": "bypass.xml"})
        assert status == 400
        assert "Direct XML import is disabled" in payload["error"]

        # Preflight faqat receipt beradi, import navbatini to'ldirmaydi.
        status, payload = _call(
            host, port, "POST", "/preflight", json_body={"manifest_path": str(manifest)}
        )
        assert status == 200
        receipt_id = payload["receipt"]["receipt_id"]
        assert payload["receipt"]["bridge_command_queued"] is False
        _run_independent_receipt_validator(payload["receipt"], tmp_path, "pending")

        # Explicit confirmation bo'lmasa import navbatga tushmaydi.
        status, payload = _call(
            host, port, "POST", f"/confirm/{receipt_id}", json_body={"confirmed": False}
        )
        assert status == 400
        assert "confirmed=true" in payload["error"]

        status, payload = _call(
            host, port, "POST", f"/confirm/{receipt_id}", json_body={"confirmed": True}
        )
        assert status == 202
        command_id = payload["command"]["id"]
        status, confirmed_receipt = _call(host, port, "GET", f"/preflight/{receipt_id}")
        assert status == 200
        _run_independent_receipt_validator(confirmed_receipt["receipt"], tmp_path, "queued")
        assert payload["command"]["user_confirmed"] is True
        assert payload["command"]["confirmation_required"] is False

        # Bir receipt takror tasdiqlansa ham yangi command yaratilmaydi.
        status, repeated = _call(
            host, port, "POST", f"/confirm/{receipt_id}", json_body={"confirmed": True}
        )
        assert status == 202
        assert repeated["command"]["id"] == command_id

        status, payload = _call(host, port, "GET", "/next")
        assert status == 200
        assert payload["command"]["id"] == command_id

        status, payload = _call(host, port, "GET", f"/result/{command_id}")
        assert status == 200
        assert payload == {"result": None}

        status, payload = _call(
            host, port, "POST", f"/result/{command_id}", json_body={"ok": True, "message": "ok"}
        )
        assert status == 200
        assert payload == {"ok": True}

        status, payload = _call(host, port, "GET", f"/result/{command_id}")
        assert status == 200
        assert payload == {"result": {"ok": True, "message": "ok"}}

        status, payload = _call(host, port, "GET", f"/result/{'a' * 32}")
        assert status == 404
        assert payload == {"error": "unknown_command"}

        status, payload = _call(host, port, "GET", "/nope")
        assert status == 404
        assert payload == {"error": "not_found"}
    finally:
        bridge.stop()


# --- 148-151, 157, 160, 162-166, 170-172: POST xato yo'llari ----------------


def test_http_post_rejects_malformed_requests(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token=_TOKEN)
    host, port = bridge.start(port=0)
    try:
        # 401: noto'g'ri token -> do_POST erta qaytadi (148-qator).
        status, payload = _call(host, port, "POST", "/command", token="wrong", raw_body=b"")
        assert status == 401
        assert payload == {"error": "unauthorized"}

        # 415: JSON bo'lmagan Content-Type (tana bo'sh — server uni o'qimaydi).
        status, payload = _call(
            host, port, "POST", "/command", raw_body=b"", content_type="text/plain"
        )
        assert status == 415
        assert payload == {"error": "application_json_required"}

        # 400: bo'sh tana (Content-Length 0).
        status, _payload = _call(host, port, "POST", "/command", raw_body=b"")
        assert status == 400

        # 400: JSON obyekt emas.
        status, payload = _call(host, port, "POST", "/command", json_body=[])
        assert status == 400
        assert payload == {"error": "JSON object required."}

        # 400: import endpoint receipt confirmationni chetlab o'tolmaydi.
        status, payload = _call(host, port, "POST", "/command", json_body={"path": "   "})
        assert status == 400
        assert "Direct XML import is disabled" in payload["error"]

        # 400: e'lon qilinmagan command natijasi.
        status, _payload = _call(
            host, port, "POST", f"/result/{'b' * 32}", json_body={"ok": True, "message": "x"}
        )
        assert status == 400

        # 404: noma'lum POST marshruti.
        status, payload = _call(host, port, "POST", "/nope", json_body={"a": 1})
        assert status == 404
        assert payload == {"error": "not_found"}
    finally:
        bridge.stop()


# --- 185: XML bo'lmagan fayl rad etiladi ------------------------------------


def test_enqueue_rejects_non_xml_and_malformed_xml(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    note = tmp_path / "note.txt"
    note.write_text("x", encoding="utf-8")
    with pytest.raises(PremiereBridgeError, match="mavjud XML fayl"):
        bridge._enqueue_import_xml(str(note))

    broken = tmp_path / "broken.xml"
    broken.write_text("<xmeml><sequence>", encoding="utf-8")
    with pytest.raises(PremiereBridgeError, match="sintaksisi"):
        bridge._enqueue_import_xml(str(broken))


# --- 211-212: to'la navbat queue.Full yo'li --------------------------------


def test_enqueue_reports_full_queue(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    bridge._commands = queue.Queue(maxsize=1)
    bridge._commands.put_nowait({"id": "seed"})

    with pytest.raises(PremiereBridgeError, match="navbati to'la"):
        bridge._enqueue_import_xml(str(_xml(tmp_path)))


# --- 223: noto'g'ri command id ---------------------------------------------


def test_record_result_rejects_invalid_command_id(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)

    with pytest.raises(PremiereBridgeError, match="Invalid command id"):
        bridge.record_result("short", {"ok": True, "message": ""})
    with pytest.raises(PremiereBridgeError, match="Invalid command id"):
        bridge.record_result("z" * 32, {"ok": True, "message": ""})


# --- 236-238: natijalar ombori cheklangan -----------------------------------


def test_result_store_is_bounded(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    xml = _xml(tmp_path)
    for _ in range(PremiereBridge.MAX_STORED_RESULTS + 1):
        command = bridge._enqueue_import_xml(str(xml))
        assert bridge._take_next_command() is not None
        bridge.record_result(command["id"], {"ok": True, "message": "done"})

    assert len(bridge._results) == PremiereBridge.MAX_STORED_RESULTS
    assert len(bridge._issued_commands) == PremiereBridge.MAX_STORED_RESULTS


# --- 244, 257->exit: hayot tsikli qo'riqchilari ----------------------------


def test_lifecycle_guards(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token=_TOKEN)
    bridge.stop()  # server yo'q -> 257 shoxi false

    bridge.start(port=0)
    try:
        with pytest.raises(PremiereBridgeError, match="allaqachon"):
            bridge.start(port=0)
    finally:
        bridge.stop()


# --- 265: tirik thread join qilinadi ---------------------------------------


def test_stop_joins_live_thread(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    calls: dict[str, object] = {}

    class FakeServer:
        def shutdown(self) -> None:
            calls["shutdown"] = True

        def server_close(self) -> None:
            calls["close"] = True

    class FakeThread:
        def is_alive(self) -> bool:
            return True

        def join(self, timeout: float | None = None) -> None:
            calls["join"] = timeout

    bridge._server = FakeServer()  # type: ignore[assignment]
    bridge._thread = FakeThread()  # type: ignore[assignment]

    bridge.stop()

    assert calls == {"shutdown": True, "close": True, "join": 2.0}
    assert bridge._server is None
    assert bridge._thread is None


def _synthetic_handoff(tmp_path: Path) -> tuple[Path, Path, Path]:
    import hashlib
    import json

    source = tmp_path / "SOURCE"
    output = tmp_path / "OUTPUT"
    package = output / "handoff"
    (source / "CAM_A").mkdir(parents=True)
    (source / "CAM_B").mkdir(parents=True)
    package.mkdir(parents=True)
    a = source / "CAM_A" / "a.mp4"
    b = source / "CAM_B" / "b.mp4"
    a.write_bytes(b"synthetic-A")
    b.write_bytes(b"synthetic-B")
    xml = package / "timeline.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><media><video>'
        '<track><clipitem id="a"><file id="fa"><pathurl>'
        + a.as_uri()
        + "</pathurl></file></clipitem></track>"
        '<track><clipitem id="b"><file id="fb"><pathurl>'
        + b.as_uri()
        + "</pathurl></file></clipitem></track>"
        "</video></media></sequence></xmeml>",
        encoding="utf-8",
    )
    payload = {
        "schema": "studio-ai-premiere-handoff/1",
        "status": "ready_for_user_review",
        "source_policy": "read_only",
        "automatic_import": False,
        "import_requires_user_confirmation": True,
        "xml_file": "timeline.xml",
        "xml_sha256": hashlib.sha256(xml.read_bytes()).hexdigest(),
        "sync_map_sha256": "a" * 64,
        "media": [
            {"media_id": "a", "relative_path": "CAM_A/a.mp4", "size_bytes": 11, "sha256": "b" * 64},
            {"media_id": "b", "relative_path": "CAM_B/b.mp4", "size_bytes": 11, "sha256": "c" * 64},
        ],
    }
    manifest = package / "handoff.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    return source, output, manifest


def test_bridge_package_preflight_returns_non_authorizing_idempotent_receipt(
    tmp_path: Path,
) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source)
    first = bridge.preflight_package(str(manifest))
    second = bridge.preflight_package(str(manifest))
    assert first["receipt_id"] == second["receipt_id"]
    assert first["status"] == "ready_for_user_review"
    assert first["import_authorized"] is False
    assert first["user_confirmation_required"] is True
    assert first["bridge_command_queued"] is False
    assert bridge._take_next_command() is None


def test_bridge_package_preflight_rejects_when_source_root_missing(tmp_path: Path) -> None:
    _source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output)
    with pytest.raises(PremiereBridgeError, match="SOURCE root is not configured"):
        bridge.preflight_package(str(manifest))


def test_bridge_package_preflight_rejects_manifest_outside_output(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")
    bridge = PremiereBridge(output, source_root=source)
    with pytest.raises(PremiereBridgeError, match="inside the configured OUTPUT"):
        bridge.preflight_package(str(outside))


def test_bridge_package_preflight_rejects_modified_xml(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    (manifest.parent / "timeline.xml").write_text("<tampered/>", encoding="utf-8")
    bridge = PremiereBridge(output, source_root=source)
    with pytest.raises(PremiereBridgeError, match="SHA-256"):
        bridge.preflight_package(str(manifest))


def test_bridge_http_preflight_returns_receipt_without_queuing_import(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source, token=_TOKEN)
    host, port = bridge.start(port=0)
    try:
        status, payload = _call(
            host, port, "POST", "/preflight", json_body={"manifest_path": str(manifest)}
        )
        assert status == 200
        receipt = payload["receipt"]
        assert receipt["import_authorized"] is False
        assert receipt["bridge_command_queued"] is False
        status, fetched = _call(host, port, "GET", f"/preflight/{receipt['receipt_id']}")
        assert status == 200
        assert fetched["receipt"]["receipt_id"] == receipt["receipt_id"]
        assert bridge._take_next_command() is None
    finally:
        bridge.stop()


def test_bridge_rechecks_package_before_confirmation(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source)
    receipt = bridge.preflight_package(str(manifest))
    (manifest.parent / "timeline.xml").write_text("<tampered/>", encoding="utf-8")
    with pytest.raises(PremiereBridgeError, match=r"preflight failed|SHA-256"):
        bridge.confirm_package_import(receipt["receipt_id"], confirmed=True)
    assert bridge._take_next_command() is None


def test_bridge_confirmation_requires_true_boolean(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source)
    receipt = bridge.preflight_package(str(manifest))
    with pytest.raises(PremiereBridgeError, match="Explicit user confirmation"):
        bridge.confirm_package_import(receipt["receipt_id"], confirmed=False)
    assert bridge._take_next_command() is None


def _run_independent_receipt_validator(receipt: dict[str, Any], tmp_path: Path, label: str) -> None:
    receipt_file = tmp_path / f"{label}-bridge-receipt.json"
    receipt_file.write_text(json.dumps(receipt), encoding="utf-8")
    validator = (
        Path(__file__).resolve().parents[2]
        / "tools"
        / "sync_validation"
        / "validate_bridge_receipt.py"
    )
    result = subprocess.run(
        [sys.executable, str(validator), str(receipt_file)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr



def test_bridge_server_enforces_license_before_import_confirmation(tmp_path: Path) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(
        output,
        source_root=source,
        entitlement_check=lambda: False,
    )
    receipt = bridge.preflight_package(str(manifest))

    with pytest.raises(PremiereBridgeError, match="Faol litsenziya talab qilinadi"):
        bridge.confirm_package_import(receipt["receipt_id"], confirmed=True)

    assert bridge._take_next_command() is None

def test_confirmed_package_command_is_fully_authorized_before_queue_visibility(
    tmp_path: Path,
) -> None:
    source, output, manifest = _synthetic_handoff(tmp_path)
    bridge = PremiereBridge(output, source_root=source)
    receipt = bridge.preflight_package(str(manifest))

    command = bridge.confirm_package_import(receipt["receipt_id"], confirmed=True)
    visible = bridge._take_next_command()

    assert visible == command
    assert visible is not None
    assert visible["user_confirmed"] is True
    assert visible["confirmation_required"] is False
    assert visible["receipt_id"] == receipt["receipt_id"]
    assert len(visible["xml_sha256"]) == 64
