"""Authenticated loopback command broker for explicit Premiere actions."""

from __future__ import annotations

import json
import queue
import secrets
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.etree import ElementTree as ET


class PremiereBridgeError(ValueError):
    """Raised when a bridge request violates its local safety contract."""


class PremiereBridge:
    """Local-only broker; it never launches Premiere or edits a project by itself."""

    MAX_REQUEST_BYTES = 65536
    MAX_XML_BYTES = 16 * 1024 * 1024
    MAX_PENDING_COMMANDS = 64
    MAX_STORED_RESULTS = 128

    def __init__(self, output_root: Path, *, token: str | None = None) -> None:
        self.output_root = output_root.resolve(strict=True)
        if not self.output_root.is_dir():
            raise PremiereBridgeError("Output root must be an existing directory.")
        self.token = token or secrets.token_urlsafe(32)
        self._commands: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=self.MAX_PENDING_COMMANDS)
        self._issued_commands: set[str] = set()
        self._commands_by_id: dict[str, dict[str, Any]] = {}
        self._delivered_commands: set[str] = set()
        self._results: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def _authorized(self, handler: BaseHTTPRequestHandler) -> bool:
        supplied = handler.headers.get("Authorization", "")
        return secrets.compare_digest(supplied, f"Bearer {self.token}")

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
            server_version = "AIEditorLocalBridge/2"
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
                            "protocol_version": 2,
                            "capabilities": ["import_fcp7_xml"],
                        },
                    )
                elif route == "/next":
                    self._send(200, {"command": bridge._take_next_command()})
                elif route == "/pending":
                    self._send(200, {"commands": bridge._pending_commands()})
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
                    if length < 1 or length > bridge.MAX_REQUEST_BYTES:
                        raise PremiereBridgeError("Invalid request size.")
                    payload = json.loads(self.rfile.read(length).decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise PremiereBridgeError("JSON object required.")
                    if route == "/command":
                        raw_path = payload.get("path")
                        if not isinstance(raw_path, str) or not raw_path.strip():
                            raise PremiereBridgeError("A non-empty XML path is required.")
                        command = bridge.enqueue_import_xml(raw_path)
                        self._send(202, {"command": command})
                    elif route.startswith("/result/"):
                        command_id = route.rsplit("/", 1)[-1]
                        bridge.record_result(command_id, payload)
                        self._send(200, {"ok": True})
                    else:
                        self._send(404, {"error": "not_found"})
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})

        return Handler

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
        command_id = uuid.uuid4().hex
        command = {
            "id": command_id,
            "action": "import_xml",
            "path": str(candidate),
            "confirmation_required": True,
        }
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
