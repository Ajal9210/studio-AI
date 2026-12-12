"""Authenticated loopback command broker for explicit Premiere actions."""

from __future__ import annotations

import json
import os
import queue
import secrets
import threading
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree as ET


class PremiereBridgeError(ValueError):
    """Raised when a bridge request violates its local safety contract."""


def default_bridge_dir() -> Path:
    """Return per-user local storage directory for Premiere Bridge pairing metadata."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KarimovProduction" / "AIEditor" / "bridge"
    return Path.home() / "AppData" / "Local" / "KarimovProduction" / "AIEditor" / "bridge"


def load_or_create_bridge_token(bridge_dir: Path | None = None) -> str:
    """Load or generate a persistent loopback pairing token outside SOURCE/OUTPUT."""
    root = (bridge_dir or default_bridge_dir()).resolve()
    pairing_file = root / "pairing.json"
    if pairing_file.is_file():
        try:
            data = json.loads(pairing_file.read_text(encoding="utf-8"))
            existing = data.get("token") if isinstance(data, dict) else None
            if isinstance(existing, str) and len(existing) >= 24:
                return existing
        except (OSError, json.JSONDecodeError):
            pass
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    payload = {
        "schema": "studio-ai-bridge-pairing/1",
        "token": token,
        "created_at": datetime.now(UTC).isoformat(),
    }
    pairing_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return token


def save_bridge_token(token: str, bridge_dir: Path | None = None) -> Path:
    """Persist a rotated pairing token atomically."""
    if len(token.strip()) < 16:
        raise PremiereBridgeError("Pairing token must be at least 16 characters.")
    root = (bridge_dir or default_bridge_dir()).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pairing_file = root / "pairing.json"
    payload = {
        "schema": "studio-ai-bridge-pairing/1",
        "token": token.strip(),
        "updated_at": datetime.now(UTC).isoformat(),
    }
    pairing_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return pairing_file


class PremiereBridge:
    """Local-only broker; it never launches Premiere or edits a project by itself."""

    MAX_REQUEST_BYTES = 65536
    MAX_SNAPSHOT_BYTES = 1024 * 1024
    MAX_XML_BYTES = 16 * 1024 * 1024
    MAX_PENDING_COMMANDS = 64
    MAX_STORED_RESULTS = 128

    def __init__(
        self,
        output_root: Path,
        *,
        token: str | None = None,
        bridge_dir: Path | None = None,
    ) -> None:
        self.output_root = output_root.resolve(strict=True)
        if not self.output_root.is_dir():
            raise PremiereBridgeError("Output root must be an existing directory.")
        self._bridge_dir = bridge_dir.resolve() if bridge_dir is not None else None
        if token is not None:
            self.token = token
        elif self._bridge_dir is not None:
            self.token = load_or_create_bridge_token(self._bridge_dir)
        else:
            self.token = secrets.token_urlsafe(32)
        self._commands: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=self.MAX_PENDING_COMMANDS)
        self._issued_commands: set[str] = set()
        self._commands_by_id: dict[str, dict[str, Any]] = {}
        self._delivered_commands: set[str] = set()
        self._results: dict[str, dict[str, Any]] = {}
        self._latest_snapshot: dict[str, Any] | None = None
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def rotate_token(self) -> str:
        """Rotate the bridge pairing token and persist if bridge_dir is configured."""
        new_token = secrets.token_urlsafe(32)
        with self._lock:
            self.token = new_token
        if self._bridge_dir is not None:
            save_bridge_token(new_token, self._bridge_dir)
        return new_token

    def latest_sequence_snapshot(self) -> dict[str, Any] | None:
        """Return the last sequence snapshot reported by the Premiere panel."""
        with self._lock:
            return dict(self._latest_snapshot) if self._latest_snapshot is not None else None

    def record_sequence_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Store a validated sequence snapshot from Premiere without touching source files."""
        seq_name = snapshot.get("sequence_name")
        tracks = snapshot.get("tracks")
        if not isinstance(seq_name, str) or not seq_name.strip():
            raise PremiereBridgeError("Snapshot must include a non-empty sequence_name.")
        if not isinstance(tracks, list):
            raise PremiereBridgeError("Snapshot tracks must be a list.")
        stored = {
            "sequence_name": seq_name.strip()[:200],
            "tracks": tracks,
            "captured_at": datetime.now(UTC).isoformat(),
            "source_policy": "read_only",
        }
        with self._lock:
            self._latest_snapshot = stored
        return dict(stored)

    def _authorized(self, handler: BaseHTTPRequestHandler) -> bool:
        supplied = handler.headers.get("Authorization", "")
        with self._lock:
            expected = f"Bearer {self.token}"
        return secrets.compare_digest(supplied, expected)

    @staticmethod
    def _allowed_origin(handler: BaseHTTPRequestHandler) -> bool:
        # CEP panels using a local file entry point report the opaque origin "null".
        # Native/local clients may omit Origin; arbitrary web origins are rejected.
        return handler.headers.get("Origin") in {None, "null"}

    def _take_next_command(self) -> dict[str, Any] | None:
        with self._lock:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return None
            self._delivered_commands.add(str(command["id"]))
            return command

    def _pending_commands(self) -> list[dict[str, Any]]:
        """Return commands delivered to a panel but not yet acknowledged."""
        with self._lock:
            return [
                dict(command)
                for command_id, command in self._commands_by_id.items()
                if command_id in self._delivered_commands and command_id not in self._results
            ]

    def _new_handler(self) -> type[BaseHTTPRequestHandler]:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "AIEditorLocalBridge/3"
            sys_version = ""

            def log_message(self, _format: str, *_args: object) -> None:
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                body = (
                    b""
                    if status == 204
                    else json.dumps(payload, ensure_ascii=False).encode("utf-8")
                )
                self.send_response(status)
                if status != 204:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                origin = self.headers.get("Origin")
                if origin == "null":
                    self.send_header("Access-Control-Allow-Origin", "null")
                    self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header("Access-Control-Max-Age", "600")
                    self.send_header("Vary", "Origin")
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _preflight_checks(self) -> bool:
                if self.client_address[0] not in {"127.0.0.1", "::1"}:
                    self._send(403, {"error": "loopback_only"})
                    return False
                if not bridge._allowed_origin(self):
                    self._send(403, {"error": "origin_not_allowed"})
                    return False
                return True

            def _request_checks(self) -> bool:
                if not self._preflight_checks():
                    return False
                if not bridge._authorized(self):
                    self._send(401, {"error": "unauthorized"})
                    return False
                return True

            def do_OPTIONS(self) -> None:
                if not self._preflight_checks():
                    return
                if self.headers.get("Origin") != "null":
                    self._send(403, {"error": "preflight_origin_required"})
                    return
                self._send(204, {})

            def do_GET(self) -> None:
                if not self._request_checks():
                    return
                route = urlparse(self.path).path
                if route == "/health":
                    self._send(
                        200,
                        {
                            "ok": True,
                            "service": "AI Editor Premiere Bridge",
                            "protocol_version": 3,
                            "capabilities": [
                                "import_fcp7_xml",
                                "import_timeline_v3_xml",
                                "inspect_sequence",
                                "persistent_pairing",
                            ],
                        },
                    )
                elif route == "/next":
                    self._send(200, {"command": bridge._take_next_command()})
                elif route == "/pending":
                    self._send(200, {"commands": bridge._pending_commands()})
                elif route == "/sequence-snapshot":
                    self._send(200, {"snapshot": bridge.latest_sequence_snapshot()})
                elif route.startswith("/result/"):
                    command_id = route.rsplit("/", 1)[-1]
                    with bridge._lock:
                        if command_id not in bridge._issued_commands:
                            self._send(404, {"error": "unknown_command"})
                            return
                        result = bridge._results.get(command_id)
                    self._send(200, {"result": result})
                else:
                    self._send(404, {"error": "not_found"})

            def do_POST(self) -> None:
                if not self._request_checks():
                    return
                if self.headers.get_content_type() != "application/json":
                    self._send(415, {"error": "application_json_required"})
                    return
                route = urlparse(self.path).path
                try:
                    raw_length = self.headers.get("Content-Length", "0")
                    length = int(raw_length)
                    limit = (
                        bridge.MAX_SNAPSHOT_BYTES
                        if route == "/sequence-snapshot"
                        else bridge.MAX_REQUEST_BYTES
                    )
                    if length < 1 or length > limit:
                        raise PremiereBridgeError("Invalid request size.")
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise PremiereBridgeError("JSON object required.")
                    if route == "/command":
                        action = payload.get("action", "import_xml")
                        if action == "inspect_sequence":
                            seq_name = str(payload.get("sequence_name", "")).strip()
                            command = bridge.enqueue_inspect_sequence(seq_name)
                        else:
                            raw_path = payload.get("path")
                            if not isinstance(raw_path, str) or not raw_path.strip():
                                raise PremiereBridgeError("A non-empty XML path is required.")
                            command = bridge.enqueue_import_xml(raw_path)
                        self._send(202, {"command": command})
                    elif route == "/sequence-snapshot":
                        stored = bridge.record_sequence_snapshot(payload)
                        self._send(200, {"ok": True, "snapshot": stored})
                    elif route.startswith("/result/"):
                        command_id = route.rsplit("/", 1)[-1]
                        bridge.record_result(command_id, payload)
                        self._send(200, {"ok": True})
                    else:
                        self._send(404, {"error": "not_found"})
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})

        return Handler

    def _enqueue_command(self, command: dict[str, Any]) -> dict[str, Any]:
        command_id = str(command["id"])
        with self._lock:
            outstanding = len(self._issued_commands - self._results.keys())
            if outstanding >= self.MAX_PENDING_COMMANDS:
                raise PremiereBridgeError(
                    "Bridge navbati to'la. Avval kutilayotgan buyruqlarni yakunlang."
                )
            try:
                self._commands.put_nowait(command)
            except queue.Full as exc:
                raise PremiereBridgeError(
                    "Bridge navbati to'la. Avval kutilayotgan buyruqlarni yakunlang."
                ) from exc
            self._issued_commands.add(command_id)
            self._commands_by_id[command_id] = command
        return command

    def enqueue_import_xml(self, raw_path: str) -> dict[str, Any]:
        candidate = Path(raw_path).resolve(strict=True)
        if not candidate.is_relative_to(self.output_root):
            raise PremiereBridgeError("XML faqat tasdiqlangan output papkasidan bo'lishi mumkin.")
        if candidate.suffix.casefold() != ".xml" or not candidate.is_file():
            raise PremiereBridgeError("Import uchun mavjud XML fayl talab qilinadi.")
        if candidate.stat().st_size > self.MAX_XML_BYTES:
            raise PremiereBridgeError("XML file exceeds the 16 MB safety limit.")
        try:
            root = ET.parse(candidate).getroot()
        except ET.ParseError as exc:
            raise PremiereBridgeError("XML sintaksisi noto'g'ri.") from exc
        if root.tag != "xmeml" or root.find("sequence") is None:
            raise PremiereBridgeError("Fayl Premiere uchun FCP7 sequence XML emas.")
        command = {
            "id": uuid.uuid4().hex,
            "action": "import_xml",
            "path": str(candidate),
            "confirmation_required": True,
        }
        return self._enqueue_command(command)

    def enqueue_inspect_sequence(self, sequence_name: str = "") -> dict[str, Any]:
        """Queue a read-only Premiere sequence inspection for edit preservation."""
        command = {
            "id": uuid.uuid4().hex,
            "action": "inspect_sequence",
            "sequence_name": sequence_name.strip()[:200],
            "confirmation_required": False,
        }
        return self._enqueue_command(command)

    def record_result(self, command_id: str, result: dict[str, Any]) -> None:
        if len(command_id) != 32 or any(
            character not in "0123456789abcdef" for character in command_id
        ):
            raise PremiereBridgeError("Invalid command id.")
        ok = result.get("ok")
        message = result.get("message", "")
        if not isinstance(ok, bool) or not isinstance(message, str):
            raise PremiereBridgeError("Result must contain boolean ok and string message.")
        safe_result = {"ok": ok, "message": message[:1000]}
        with self._lock:
            if command_id not in self._issued_commands:
                raise PremiereBridgeError("Result does not belong to an issued command.")
            if command_id in self._results:
                raise PremiereBridgeError("A result has already been recorded for this command.")
            self._results[command_id] = safe_result
            while len(self._results) > self.MAX_STORED_RESULTS:
                oldest_id = next(iter(self._results))
                self._results.pop(oldest_id)
                self._issued_commands.discard(oldest_id)
                self._commands_by_id.pop(oldest_id, None)
                self._delivered_commands.discard(oldest_id)

    def start(self, host: str = "127.0.0.1", port: int = 8765) -> tuple[str, int]:
        if host != "127.0.0.1":
            raise PremiereBridgeError("Bridge faqat 127.0.0.1 loopback manzilida ishlaydi.")
        if self._server is not None:
            raise PremiereBridgeError("Bridge allaqachon ishga tushgan.")
        self._server = ThreadingHTTPServer((host, port), self._new_handler())
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="ai-editor-premiere-bridge",
            daemon=True,
        )
        self._thread.start()
        address, actual_port = self._server.server_address[:2]
        return str(address), int(actual_port)

    def stop(self) -> None:
        if self._server is not None:
            server = self._server
            thread = self._thread
            self._server = None
            self._thread = None
            server.shutdown()
            server.server_close()
            if thread is not None and thread.is_alive():
                thread.join(timeout=2.0)


__all__ = [
    "PremiereBridge",
    "PremiereBridgeError",
    "default_bridge_dir",
    "load_or_create_bridge_token",
    "save_bridge_token",
]
