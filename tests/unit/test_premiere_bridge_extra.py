"""``premiere_bridge`` uchun qo'shimcha xato-yo'l va HTTP-marshrut testlari.

Mavjud ``test_premiere_bridge.py`` ni **to'ldiradi**. Hamma narsa sintetik:
bridge faqat 127.0.0.1 loopback'da, vaqtincha papkada ishlaydi; Premiere
ishga tushirilmaydi va hech qanday haqiqiy loyiha fayli ochilmaydi.
"""

from __future__ import annotations

import json
import queue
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
    bridge = PremiereBridge(tmp_path, token=_TOKEN)
    host, port = bridge.start(port=0)
    try:
        status, payload = _call(host, port, "GET", "/next")
        assert status == 200
        assert payload == {"command": None}

        xml = _xml(tmp_path)
        status, payload = _call(host, port, "POST", "/command", json_body={"path": str(xml)})
        assert status == 202
        command_id = payload["command"]["id"]

        status, payload = _call(host, port, "GET", "/next")
        assert status == 200
        assert payload["command"]["id"] == command_id

        # Natija hali yozilmagan -> null.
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

        # E'lon qilinmagan command -> 404 unknown_command.
        status, payload = _call(host, port, "GET", f"/result/{'a' * 32}")
        assert status == 404
        assert payload == {"error": "unknown_command"}

        # Noma'lum marshrut -> 404 not_found.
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

        # 400: bo'sh XML yo'li.
        status, payload = _call(host, port, "POST", "/command", json_body={"path": "   "})
        assert status == 400
        assert "XML path" in payload["error"]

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
        bridge.enqueue_import_xml(str(note))

    broken = tmp_path / "broken.xml"
    broken.write_text("<xmeml><sequence>", encoding="utf-8")
    with pytest.raises(PremiereBridgeError, match="sintaksisi"):
        bridge.enqueue_import_xml(str(broken))


# --- 211-212: to'la navbat queue.Full yo'li --------------------------------


def test_enqueue_reports_full_queue(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    bridge._commands = queue.Queue(maxsize=1)
    bridge._commands.put_nowait({"id": "seed"})

    with pytest.raises(PremiereBridgeError, match="navbati to'la"):
        bridge.enqueue_import_xml(str(_xml(tmp_path)))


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
        command = bridge.enqueue_import_xml(str(xml))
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
