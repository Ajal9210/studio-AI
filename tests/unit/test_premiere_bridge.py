from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from wedding_editor.premiere_bridge import PremiereBridge, PremiereBridgeError
from wedding_editor.premiere_qc import SNAPSHOT_SCHEMA


def _xml_file(root: Path) -> Path:
    path = root / "premiere_import.xml"
    path.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><name>Test</name></sequence></xmeml>',
        encoding="utf-8",
    )
    return path


def test_bridge_queues_only_valid_output_xml(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    xml = _xml_file(tmp_path)
    command = bridge._enqueue_import_xml(str(xml))
    assert command["action"] == "import_xml"
    assert command["confirmation_required"] is True
    assert Path(command["path"]) == xml.resolve()


def test_bridge_rejects_paths_outside_output_root(tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    outside = _xml_file(tmp_path)
    bridge = PremiereBridge(output)
    with pytest.raises(PremiereBridgeError, match="output"):
        bridge._enqueue_import_xml(str(outside))


def test_bridge_rejects_non_fcp_xml(tmp_path: Path) -> None:
    path = tmp_path / "not-a-sequence.xml"
    path.write_text("<project/>", encoding="utf-8")
    bridge = PremiereBridge(tmp_path)
    with pytest.raises(PremiereBridgeError, match="FCP7"):
        bridge._enqueue_import_xml(str(path))


def test_bridge_rejects_oversized_xml(tmp_path: Path) -> None:
    path = _xml_file(tmp_path)
    path.write_bytes(b" " * (PremiereBridge.MAX_XML_BYTES + 1))
    bridge = PremiereBridge(tmp_path)
    with pytest.raises(PremiereBridgeError, match="16 MB"):
        bridge._enqueue_import_xml(str(path))


def test_bridge_rejects_results_for_unissued_commands(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    with pytest.raises(PremiereBridgeError, match="issued command"):
        bridge.record_result("a" * 32, {"ok": True, "message": "forged"})


def test_bridge_rejects_duplicate_or_malformed_results(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    command = bridge._enqueue_import_xml(str(_xml_file(tmp_path)))
    with pytest.raises(PremiereBridgeError, match="boolean ok"):
        bridge.record_result(command["id"], {"ok": "true", "message": "bad"})
    bridge.record_result(command["id"], {"ok": True, "message": "imported"})
    with pytest.raises(PremiereBridgeError, match="already been recorded"):
        bridge.record_result(command["id"], {"ok": False, "message": "duplicate"})


def test_bridge_queue_is_bounded(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    xml = _xml_file(tmp_path)
    for _ in range(PremiereBridge.MAX_PENDING_COMMANDS):
        bridge._enqueue_import_xml(str(xml))
    with pytest.raises(PremiereBridgeError, match="navbati to'la"):
        bridge._enqueue_import_xml(str(xml))


def test_bridge_bounds_commands_even_after_the_panel_polls_them(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    xml = _xml_file(tmp_path)
    for _ in range(PremiereBridge.MAX_PENDING_COMMANDS):
        bridge._enqueue_import_xml(str(xml))
    for _ in range(PremiereBridge.MAX_PENDING_COMMANDS):
        assert bridge._take_next_command() is not None
    with pytest.raises(PremiereBridgeError, match="navbati to'la"):
        bridge._enqueue_import_xml(str(xml))


def test_bridge_http_requires_token_and_stays_on_loopback(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        url = f"http://{host}:{port}/health"
        with pytest.raises(urllib.error.HTTPError) as unauthorized:
            urllib.request.urlopen(url, timeout=2)
        assert unauthorized.value.code == 401

        request = urllib.request.Request(url, headers={"Authorization": "Bearer unit-test-token"})
        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["ok"] is True
        assert payload["protocol_version"] == 2
    finally:
        bridge.stop()


def test_bridge_http_rejects_foreign_origin(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        request = urllib.request.Request(
            f"http://{host}:{port}/health",
            headers={
                "Authorization": "Bearer unit-test-token",
                "Origin": "https://attacker.example",
            },
        )
        with pytest.raises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(request, timeout=2)
        assert denied.value.code == 403
    finally:
        bridge.stop()


@pytest.mark.parametrize("origin", ["null", "file://"])
def test_bridge_http_preflight_accepts_cep_file_origins(tmp_path: Path, origin: str) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        request = urllib.request.Request(
            f"http://{host}:{port}/health",
            method="OPTIONS",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            assert response.status == 204
            assert response.read() == b""
            assert response.headers["Access-Control-Allow-Origin"] == origin
    finally:
        bridge.stop()


def test_bridge_http_result_requires_issued_command_and_valid_json(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        url = f"http://{host}:{port}/result/{'b' * 32}"
        request = urllib.request.Request(
            url,
            data=json.dumps({"ok": True, "message": "forged"}).encode("utf-8"),
            headers={
                "Authorization": "Bearer unit-test-token",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(request, timeout=2)
        assert denied.value.code == 400
    finally:
        bridge.stop()


def test_bridge_refuses_non_loopback_bind(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path)
    with pytest.raises(PremiereBridgeError, match=r"127\.0\.0\.1"):
        bridge.start(host="0.0.0.0")


def test_bridge_recovers_delivered_command_after_panel_reconnect(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        command = bridge._enqueue_import_xml(str(_xml_file(tmp_path)))
        request = urllib.request.Request(
            f"http://{host}:{port}/next",
            headers={"Authorization": "Bearer unit-test-token"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            delivered = json.loads(response.read().decode("utf-8"))["command"]
        assert delivered == command

        pending_request = urllib.request.Request(
            f"http://{host}:{port}/pending",
            headers={"Authorization": "Bearer unit-test-token"},
        )
        with urllib.request.urlopen(pending_request, timeout=2) as response:
            pending = json.loads(response.read().decode("utf-8"))["commands"]
        assert pending == [command]

        bridge.record_result(command["id"], {"ok": True, "message": "imported"})
        with urllib.request.urlopen(pending_request, timeout=2) as response:
            recovered = json.loads(response.read().decode("utf-8"))["commands"]
        assert recovered == []
    finally:
        bridge.stop()


def test_bridge_pending_endpoint_requires_bearer_token(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        with pytest.raises(urllib.error.HTTPError) as denied:
            urllib.request.urlopen(f"http://{host}:{port}/pending", timeout=2)
        assert denied.value.code == 401
    finally:
        bridge.stop()



def test_bridge_http_rejects_non_finite_json_numbers(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        body = b'{"ok":NaN,"message":"bad"}'
        request = urllib.request.Request(
            f"http://{host}:{port}/result/{'c' * 32}",
            data=body,
            headers={
                "Authorization": "Bearer unit-test-token",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as rejected:
            urllib.request.urlopen(request, timeout=2)
        assert rejected.value.code == 400
        assert json.loads(rejected.value.read().decode("utf-8"))["error"] == (
            "Invalid JSON number: NaN"
        )
    finally:
        bridge.stop()


@pytest.mark.parametrize("content_length", ["+2", " 2", "2x", "9999999"])
def test_bridge_http_rejects_malformed_content_length(
    tmp_path: Path, content_length: str
) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        with socket.create_connection((host, port), timeout=2) as client:
            request = (
                "POST /result/" + "d" * 32 + " HTTP/1.1\r\n"
                "Host: localhost\r\n"
                "Authorization: Bearer unit-test-token\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {content_length}\r\n"
                "Connection: close\r\n\r\n{}"
            )
            client.sendall(request.encode("ascii"))
            response = client.recv(4096)
        assert b"400" in response.split(b"\r\n", 1)[0]
    finally:
        bridge.stop()


def test_bridge_http_rejects_truncated_request_body(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        with socket.create_connection((host, port), timeout=2) as client:
            client.sendall(
                (
                    "POST /result/" + "e" * 32 + " HTTP/1.1\r\n"
                    "Host: localhost\r\n"
                    "Authorization: Bearer unit-test-token\r\n"
                    "Content-Type: application/json\r\n"
                    "Content-Length: 20\r\n"
                    "Connection: close\r\n\r\n{}"
                ).encode("ascii")
            )
            client.shutdown(socket.SHUT_WR)
            response = b""
            while True:
                chunk = client.recv(4096)
                if not chunk:
                    break
                response += chunk
        assert b"400" in response.split(b"\r\n", 1)[0]
        assert b"Incomplete request body." in response
    finally:
        bridge.stop()

 
def _read_only_snapshot() -> dict:
    return {
        "schema": SNAPSHOT_SCHEMA,
        "status": "read",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "sequence": {"name": "Local test", "sequence_id": "seq-1"},
        "video_tracks": [{"index": 0, "clip_count": 1, "clips": [{
            "name": "clip", "start_seconds": 0, "end_seconds": 1,
            "in_seconds": 0, "out_seconds": 1,
            "media_name": "clip.mp4", "media_path": "C:\\\\Media\\\\clip.mp4"
        }]}],
        "audio_tracks": []
    }


def test_bridge_stores_read_only_premiere_inspection_locally(tmp_path: Path) -> None:
    received: list[dict] = []
    bridge = PremiereBridge(
        tmp_path,
        token="unit-test-token",
        inspection_handler=received.append,
    )
    host, port = bridge.start(port=0)
    try:
        request = urllib.request.Request(
            f"http://{host}:{port}/inspect",
            data=json.dumps({"snapshot": _read_only_snapshot()}).encode("utf-8"),
            headers={"Authorization": "Bearer unit-test-token", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            receipt = json.loads(response.read().decode("utf-8"))["inspection"]
        assert receipt["status"] == "stored_locally"
        assert receipt["clip_count"] == 1
        assert len(received) == 1
        assert received[0]["sequence"]["name"] == "Local test"
        read_request = urllib.request.Request(
            f"http://{host}:{port}/inspection",
            headers={"Authorization": "Bearer unit-test-token"},
        )
        with urllib.request.urlopen(read_request, timeout=2) as response:
            stored = json.loads(response.read().decode("utf-8"))["inspection"]
        assert stored["sequence"]["name"] == "Local test"
        assert stored["video_tracks"][0]["clips"][0]["media_path"].endswith("clip.mp4")
    finally:
        bridge.stop()


def test_bridge_rejects_mutable_premiere_inspection(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token")
    host, port = bridge.start(port=0)
    try:
        snapshot = _read_only_snapshot()
        snapshot["source_media_modified"] = True
        request = urllib.request.Request(
            f"http://{host}:{port}/inspect",
            data=json.dumps({"snapshot": snapshot}).encode("utf-8"),
            headers={"Authorization": "Bearer unit-test-token", "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as rejected:
            urllib.request.urlopen(request, timeout=2)
        assert rejected.value.code == 400
    finally:
        bridge.stop()



def test_generated_xml_import_requires_entitlement_and_explicit_confirmation(
    tmp_path: Path,
) -> None:
    xml = _xml_file(tmp_path)
    bridge = PremiereBridge(tmp_path, entitlement_check=lambda: True)
    with pytest.raises(PremiereBridgeError, match="Explicit user confirmation"):
        bridge.queue_generated_xml_import(str(xml), confirmed=False)
    command = bridge.queue_generated_xml_import(str(xml), confirmed=True)
    assert command["action"] == "import_xml"
    assert command["confirmation_required"] is False
    assert command["user_confirmed"] is True
    assert len(command["receipt_id"]) == 32
    assert len(command["xml_sha256"]) == 64
    queued = bridge._take_next_command()
    assert queued == command
    assert queued["user_confirmed"] is True
    assert queued["confirmation_required"] is False


def test_generated_xml_import_rejects_inactive_entitlement(tmp_path: Path) -> None:
    xml = _xml_file(tmp_path)
    bridge = PremiereBridge(tmp_path, entitlement_check=lambda: False)
    with pytest.raises(PremiereBridgeError, match="Faol litsenziya"):
        bridge.queue_generated_xml_import(str(xml), confirmed=True)



def test_generated_xml_import_restricts_media_to_analyzed_source_root(tmp_path: Path) -> None:
    output = tmp_path / "output"
    source = tmp_path / "source"
    other = tmp_path / "other"
    output.mkdir()
    source.mkdir()
    other.mkdir()
    media = source / "clip.mp4"
    outside_media = other / "outside.mp4"
    media.write_bytes(b"clip")
    outside_media.write_bytes(b"outside")

    def xml_for(path: Path, name: str) -> Path:
        xml = output / name
        xml.write_text(
            f'<xmeml version="5"><sequence><media><video><track><clipitem>'
            f'<file><pathurl>{path.as_uri()}</pathurl></file>'
            f'</clipitem></track></video></media></sequence></xmeml>',
            encoding="utf-8",
        )
        return xml

    bridge = PremiereBridge(output, entitlement_check=lambda: True)
    accepted = xml_for(media, "accepted.xml")
    command = bridge.queue_generated_xml_import(
        str(accepted), confirmed=True, source_root=source
    )
    assert command["action"] == "import_xml"

    rejected = xml_for(outside_media, "rejected.xml")
    with pytest.raises(PremiereBridgeError, match="SOURCE root"):
        bridge.queue_generated_xml_import(
            str(rejected), confirmed=True, source_root=source
        )



def test_bridge_manual_version_endpoint_uses_separate_callback(tmp_path: Path) -> None:
    received: list[dict] = []
    inspected: list[dict] = []
    bridge = PremiereBridge(
        tmp_path,
        token="unit-test-token",
        inspection_handler=inspected.append,
        version_handler=received.append,
    )
    host, port = bridge.start(port=0)
    try:
        request = urllib.request.Request(
            f"http://{host}:{port}/version",
            data=json.dumps({"snapshot": _read_only_snapshot()}).encode("utf-8"),
            headers={"Authorization": "Bearer unit-test-token", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            receipt = json.loads(response.read().decode("utf-8"))["version"]
        assert receipt["status"] == "accepted"
        assert receipt["sequence_name"] == "Local test"
        assert len(received) == 1
        assert inspected == []
    finally:
        bridge.stop()

def test_bridge_allows_restore_media_across_explicit_source_roots(tmp_path: Path) -> None:
    output = tmp_path / "output"
    first_root = tmp_path / "camera-a"
    second_root = tmp_path / "camera-b"
    output.mkdir()
    first_root.mkdir()
    second_root.mkdir()
    first = first_root / "a.mp4"
    second = second_root / "b.mov"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    xml = output / "restore.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><name>Restored</name>'
        '<media><video><track><clipitem><file id="a"><pathurl>' + first.as_uri() +
        '</pathurl></file></clipitem><clipitem><file id="b"><pathurl>' + second.as_uri() +
        '</pathurl></file></clipitem></track></video></media></sequence></xmeml>',
        encoding="utf-8",
    )
    bridge = PremiereBridge(output, entitlement_check=lambda: True)
    command = bridge.queue_generated_xml_import(
        str(xml), confirmed=True, source_roots=[first_root, second_root]
    )
    assert command["action"] == "import_xml"
    assert command["confirmation_required"] is False
    assert command["user_confirmed"] is True
    assert len(command["receipt_id"]) == 32


def test_bridge_rejects_restore_media_outside_every_approved_source_root(tmp_path: Path) -> None:
    output = tmp_path / "output"
    approved = tmp_path / "approved"
    outside = tmp_path / "outside"
    output.mkdir()
    approved.mkdir()
    outside.mkdir()
    media = outside / "private.mp4"
    media.write_bytes(b"x")
    xml = output / "restore.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><media><video><track>'
        '<clipitem><file id="a"><pathurl>' + media.as_uri() +
        '</pathurl></file></clipitem></track></video></media></sequence></xmeml>',
        encoding="utf-8",
    )
    bridge = PremiereBridge(output, entitlement_check=lambda: True)
    with pytest.raises(PremiereBridgeError, match="SOURCE roots"):
        bridge.queue_generated_xml_import(
            str(xml), confirmed=True, source_roots=[approved]
        )


def test_bridge_restore_requires_entitlement_and_explicit_confirmation(tmp_path: Path) -> None:
    output = tmp_path / "output"
    source = tmp_path / "source"
    output.mkdir()
    source.mkdir()
    media = source / "clip.mp4"
    media.write_bytes(b"x")
    xml = output / "restore.xml"
    xml.write_text(
        '<?xml version="1.0"?><xmeml version="5"><sequence><media><video><track>'
        '<clipitem><file id="a"><pathurl>' + media.as_uri() +
        '</pathurl></file></clipitem></track></video></media></sequence></xmeml>',
        encoding="utf-8",
    )
    denied = PremiereBridge(output, entitlement_check=lambda: False)
    with pytest.raises(PremiereBridgeError, match="litsenziya"):
        denied.queue_generated_xml_import(
            str(xml), confirmed=True, source_roots=[source]
        )
    allowed = PremiereBridge(output, entitlement_check=lambda: True)
    with pytest.raises(PremiereBridgeError, match="Explicit"):
        allowed.queue_generated_xml_import(
            str(xml), confirmed=False, source_roots=[source]
        )

def test_bridge_authorizes_only_unchanged_xml_immediately_before_import(tmp_path: Path) -> None:
    bridge = PremiereBridge(tmp_path, token="unit-test-token", entitlement_check=lambda: True)
    xml = _xml_file(tmp_path)
    command = bridge.queue_generated_xml_import(str(xml), confirmed=True)
    host, port = bridge.start(port=0)
    try:
        request = urllib.request.Request(
            f"http://{host}:{port}/authorize/{command['id']}",
            headers={"Authorization": "Bearer unit-test-token"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["authorized"] is True
        assert payload["xml_sha256"] == command["xml_sha256"]

        xml.write_text("<tampered/>", encoding="utf-8")
        with pytest.raises(urllib.error.HTTPError) as changed:
            urllib.request.urlopen(request, timeout=2)
        assert changed.value.code == 409
    finally:
        bridge.stop()
