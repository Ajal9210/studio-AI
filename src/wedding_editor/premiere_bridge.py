"""Authenticated loopback command broker for explicit Premiere actions."""

from __future__ import annotations

import hashlib
import json
import queue
import re
import secrets
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname
from xml.etree import ElementTree as ET

from wedding_editor.premiere_handoff import (
    PremiereHandoffPreflightError,
    preflight_handoff_package,
)
from wedding_editor.premiere_qc import PremiereQcError, bind_sequence_snapshot, validate_read_only_snapshot
from wedding_editor.premiere_qc_compare import compare_snapshot_to_handoff_xml


class PremiereBridgeError(ValueError):
    """Raised when a bridge request violates its local safety contract."""


class PremiereBridge:
    """Local-only broker; it never launches Premiere or edits a project by itself."""

    MAX_REQUEST_BYTES = 65536
    MAX_XML_BYTES = 16 * 1024 * 1024
    MAX_PENDING_COMMANDS = 64
    MAX_STORED_RESULTS = 128
    MAX_STORED_RECEIPTS = 128

    def __init__(
        self,
        output_root: Path,
        *,
        source_root: Path | None = None,
        token: str | None = None,
        entitlement_check: Callable[[], bool] | None = None,
        inspection_handler: Callable[[dict[str, Any]], None] | None = None,
        version_handler: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.output_root = output_root.resolve(strict=True)
        self.source_root = source_root.resolve(strict=True) if source_root is not None else None
        if self.source_root is not None and (
            self.source_root == self.output_root
            or self.source_root.is_relative_to(self.output_root)
            or self.output_root.is_relative_to(self.source_root)
        ):
            raise PremiereBridgeError("SOURCE and OUTPUT roots must be separate.")
        if not self.output_root.is_dir():
            raise PremiereBridgeError("Output root must be an existing directory.")
        self.token = token or secrets.token_urlsafe(32)
        self._entitlement_check = entitlement_check
        self._inspection_handler = inspection_handler
        self._version_handler = version_handler
        self._commands: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=self.MAX_PENDING_COMMANDS)
        self._issued_commands: set[str] = set()
        self._commands_by_id: dict[str, dict[str, Any]] = {}
        self._delivered_commands: set[str] = set()
        self._results: dict[str, dict[str, Any]] = {}
        self._sequence_snapshots: dict[str, dict[str, Any]] = {}
        self._latest_inspection: dict[str, Any] | None = None
        self._preflight_receipts: dict[str, dict[str, Any]] = {}
        self._receipts_by_manifest: dict[str, str] = {}
        self._confirming_receipts: set[str] = set()
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def _authorized(self, handler: BaseHTTPRequestHandler) -> bool:
        supplied = handler.headers.get("Authorization", "")
        return secrets.compare_digest(supplied, f"Bearer {self.token}")

    @staticmethod
    def _allowed_origin(handler: BaseHTTPRequestHandler) -> bool:
        # CEP builds may expose either the opaque "null" origin or "file://".
        # Native/local clients may omit Origin; arbitrary web origins are rejected.
        return handler.headers.get("Origin") in {None, "null", "file://"}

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
                    else json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
                )
                self.send_response(status)
                if status != 204:
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                origin = self.headers.get("Origin")
                if origin in {"null", "file://"}:
                    self.send_header("Access-Control-Allow-Origin", origin)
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
                if self.headers.get("Origin") not in {"null", "file://"}:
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
                            "capabilities": [
                                "preflight_handoff_package",
                                "confirm_import_with_receipt",
                                "revalidate_queued_xml_before_import",
                            ],
                        },
                    )
                elif route == "/next":
                    self._send(200, {"command": bridge._take_next_command()})
                elif route.startswith("/preflight/"):
                    receipt_id = route.rsplit("/", 1)[-1]
                    with bridge._lock:
                        receipt = bridge._preflight_receipts.get(receipt_id)
                    if receipt is None:
                        self._send(404, {"error": "unknown_preflight_receipt"})
                    else:
                        self._send(200, {"receipt": dict(receipt)})
                elif route == "/pending":
                    self._send(200, {"commands": bridge._pending_commands()})
                elif route == "/inspection":
                    with bridge._lock:
                        inspection = bridge._latest_inspection
                    self._send(200, {"inspection": inspection})
                elif route.startswith("/authorize/"):
                    command_id = route.rsplit("/", 1)[-1]
                    with bridge._lock:
                        command = bridge._commands_by_id.get(command_id)
                    if (
                        command is None
                        or command.get("user_confirmed") is not True
                        or command.get("confirmation_required") is not False
                        or not isinstance(command.get("receipt_id"), str)
                    ):
                        self._send(403, {"error": "import_not_authorized"})
                        return
                    try:
                        candidate = Path(str(command["path"])).resolve(strict=True)
                        if (
                            not candidate.is_relative_to(bridge.output_root)
                            or not candidate.is_file()
                            or candidate.stat().st_size > bridge.MAX_XML_BYTES
                        ):
                            raise OSError("Queued XML is no longer a safe OUTPUT file.")
                        current_hash = hashlib.sha256(candidate.read_bytes()).hexdigest()
                    except OSError:
                        self._send(409, {"error": "queued_xml_unavailable"})
                        return
                    if current_hash != command.get("xml_sha256"):
                        self._send(409, {"error": "queued_xml_changed_after_confirmation"})
                        return
                    self._send(200, {"authorized": True, "xml_sha256": current_hash})
                elif route.startswith("/qc/"):
                    command_id = route.rsplit("/", 1)[-1]
                    with bridge._lock:
                        snapshot = bridge._sequence_snapshots.get(command_id)
                    if snapshot is None:
                        self._send(404, {"error": "unknown_sequence_qc"})
                    else:
                        self._send(200, {"qc": snapshot})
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
                    raw_length = self.headers.get("Content-Length", "")
                    if not re.fullmatch(r"[0-9]{1,7}", raw_length):
                        raise PremiereBridgeError("Invalid Content-Length.")
                    length = int(raw_length)
                    route_limit = 2 * 1024 * 1024 if route in {"/inspect", "/version"} else bridge.MAX_REQUEST_BYTES
                    if length < 1 or length > route_limit:
                        raise PremiereBridgeError("Invalid request size.")
                    raw_body = self.rfile.read(length)
                    if len(raw_body) != length:
                        raise PremiereBridgeError("Incomplete request body.")
                    payload = json.loads(
                        raw_body.decode("utf-8"),
                        parse_constant=lambda value: (_ for _ in ()).throw(
                            ValueError(f"Invalid JSON number: {value}")
                        ),
                    )
                    if not isinstance(payload, dict):
                        raise PremiereBridgeError("JSON object required.")
                    if route == "/inspect":
                        snapshot = validate_read_only_snapshot(payload.get("snapshot"))
                        with bridge._lock:
                            bridge._latest_inspection = snapshot
                        sequence = snapshot.get("sequence", {})
                        clip_count = sum(track.get("clip_count", 0) for track in snapshot.get("video_tracks", []) + snapshot.get("audio_tracks", []))
                        self._send(201, {"inspection": {"schema": "studio-ai-premiere-inspection-receipt/1", "status": "stored_locally", "sequence_name": sequence.get("name"), "clip_count": clip_count}})
                        if bridge._inspection_handler is not None:
                            bridge._inspection_handler(snapshot)
                    elif route == "/version":
                        snapshot = validate_read_only_snapshot(payload.get("snapshot"))
                        sequence = snapshot.get("sequence", {})
                        clip_count = sum(
                            track.get("clip_count", 0)
                            for track in snapshot.get("video_tracks", []) + snapshot.get("audio_tracks", [])
                        )
                        self._send(201, {
                            "version": {
                                "schema": "studio-ai-premiere-version-receipt/1",
                                "status": "accepted",
                                "sequence_name": sequence.get("name"),
                                "clip_count": clip_count,
                            }
                        })
                        if bridge._version_handler is not None:
                            bridge._version_handler(snapshot)
                    elif route == "/preflight":
                        raw_manifest = payload.get("manifest_path")
                        if not isinstance(raw_manifest, str) or not raw_manifest.strip():
                            raise PremiereBridgeError(
                                "A non-empty handoff manifest path is required."
                            )
                        if bridge.source_root is None:
                            raise PremiereBridgeError(
                                "Bridge SOURCE root is not configured for package preflight."
                            )
                        receipt = bridge.preflight_package(raw_manifest)
                        self._send(200, {"receipt": receipt})
                    elif route.startswith("/confirm/"):
                        receipt_id = route.rsplit("/", 1)[-1]
                        if payload.get("confirmed") is not True:
                            raise PremiereBridgeError(
                                "Explicit confirmed=true is required before queuing import."
                            )
                        command = bridge.confirm_package_import(receipt_id, confirmed=True)
                        self._send(202, {"command": command})
                    elif route == "/command":
                        raise PremiereBridgeError(
                            "Direct XML import is disabled. Preflight a handoff package and "
                            "confirm its receipt explicitly."
                        )
                    elif route.startswith("/qc/"):
                        command_id = route.rsplit("/", 1)[-1]
                        qc = bridge.record_sequence_snapshot(command_id, payload.get("snapshot"))
                        self._send(201, {"qc": qc})
                    elif route.startswith("/result/"):
                        command_id = route.rsplit("/", 1)[-1]
                        bridge.record_result(command_id, payload)
                        self._send(200, {"ok": True})
                    else:
                        self._send(404, {"error": "not_found"})
                except (ValueError, OSError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})

        return Handler

    def preflight_package(self, raw_manifest_path: str) -> dict[str, Any]:
        """Validate a handoff package and issue a non-authorizing review receipt."""
        if self.source_root is None:
            raise PremiereBridgeError("Bridge SOURCE root is not configured for package preflight.")
        try:
            manifest = Path(raw_manifest_path).resolve(strict=True)
            if not manifest.is_relative_to(self.output_root) or not manifest.is_file():
                raise PremiereBridgeError("Manifest must be inside the configured OUTPUT root.")
            result = preflight_handoff_package(
                manifest, output_root=self.output_root, source_root=self.source_root
            )
        except (PremiereHandoffPreflightError, OSError) as exc:
            raise PremiereBridgeError(f"Handoff package preflight failed: {exc}") from exc
        manifest_digest = str(result["manifest_sha256"])
        with self._lock:
            existing_id = self._receipts_by_manifest.get(manifest_digest)
            if existing_id is not None:
                return dict(self._preflight_receipts[existing_id])
            receipt_id = uuid.uuid4().hex
            receipt = {
                "schema": "studio-ai-bridge-receipt/1",
                "receipt_id": receipt_id,
                "status": "ready_for_user_review",
                "manifest_sha256": manifest_digest,
                "manifest_path": str(manifest),
                "xml_sha256": result["xml_sha256"],
                "confirmed": False,
                "command_id": None,
                "media_count": result["media_count"],
                "import_authorized": False,
                "user_confirmation_required": True,
                "bridge_command_queued": False,
            }
            self._preflight_receipts[receipt_id] = receipt
            self._receipts_by_manifest[manifest_digest] = receipt_id
            while len(self._preflight_receipts) > self.MAX_STORED_RECEIPTS:
                oldest_id = next(
                    (
                        candidate_id
                        for candidate_id in self._preflight_receipts
                        if candidate_id not in self._confirming_receipts
                    ),
                    None,
                )
                # Keep in-flight receipts until command and receipt state commit together.
                if oldest_id is None:
                    break
                oldest = self._preflight_receipts.pop(oldest_id)
                self._receipts_by_manifest.pop(str(oldest["manifest_sha256"]), None)
            return dict(receipt)

    def confirm_package_import(self, receipt_id: str, *, confirmed: bool) -> dict[str, Any]:
        """Queue an import only after entitlement and explicit receipt confirmation."""
        if self._entitlement_check is not None and not self._entitlement_check():
            raise PremiereBridgeError(
                "Faol litsenziya talab qilinadi. Pairing token litsenziya huquqini bermaydi."
            )
        if confirmed is not True:
            raise PremiereBridgeError("Explicit user confirmation is required.")
        with self._lock:
            receipt = self._preflight_receipts.get(receipt_id)
            if receipt is None:
                raise PremiereBridgeError("Unknown or expired preflight receipt.")
            if receipt.get("confirmed") is True:
                command = receipt.get("command")
                if isinstance(command, dict):
                    return dict(command)
                raise PremiereBridgeError("Confirmed command record is unavailable.")
            if receipt_id in self._confirming_receipts:
                raise PremiereBridgeError("This receipt is already being confirmed.")
            self._confirming_receipts.add(receipt_id)

        try:
            manifest_path = str(receipt["manifest_path"])
            result = preflight_handoff_package(
                Path(manifest_path),
                output_root=self.output_root,
                source_root=self.source_root,  # type: ignore[arg-type]
            )
            if (
                result["manifest_sha256"] != receipt["manifest_sha256"]
                or result["xml_sha256"] != receipt["xml_sha256"]
            ):
                raise PremiereBridgeError(
                    "Handoff package changed after preflight; create a new receipt."
                )
            command = self._enqueue_import_xml(
                str(result["xml_path"]),
                desktop_confirmed=True,
                receipt_id=receipt_id,
            )
            with self._lock:
                current = self._preflight_receipts.get(receipt_id)
                if current is None:
                    raise PremiereBridgeError("Preflight receipt expired during confirmation.")
                current["status"] = "import_queued"
                current["confirmed"] = True
                current["import_authorized"] = True
                current["bridge_command_queued"] = True
                current["command_id"] = command["id"]
                current["command"] = dict(command)
            return dict(command)
        except (PremiereHandoffPreflightError, OSError) as exc:
            raise PremiereBridgeError(f"Pre-import verification failed: {exc}") from exc
        finally:
            with self._lock:
                self._confirming_receipts.discard(receipt_id)


    def queue_generated_xml_import(
        self,
        raw_path: str,
        *,
        confirmed: bool,
        source_root: str | Path | None = None,
        source_roots: list[str | Path] | None = None,
    ) -> dict[str, Any]:
        """Queue a generated sequence only after entitlement and user approval."""
        if self._entitlement_check is not None and not self._entitlement_check():
            raise PremiereBridgeError("Faol litsenziya talab qilinadi.")
        if confirmed is not True:
            raise PremiereBridgeError("Explicit user confirmation is required.")
        allowed_root = self.source_root
        if source_root is not None:
            try:
                allowed_root = Path(source_root).resolve(strict=True)
            except OSError as exc:
                raise PremiereBridgeError("AI sequence SOURCE root is unavailable.") from exc
            if not allowed_root.is_dir() or allowed_root == self.output_root or allowed_root.is_relative_to(self.output_root) or self.output_root.is_relative_to(allowed_root):
                raise PremiereBridgeError("AI sequence SOURCE and OUTPUT roots must be separate directories.")
        roots: list[Path] = []
        if allowed_root is not None:
            roots.append(allowed_root)
        if source_roots is not None:
            if not isinstance(source_roots, list) or len(source_roots) > 256:
                raise PremiereBridgeError("Invalid SOURCE roots for Premiere restore.")
            for raw_root in source_roots:
                try:
                    root = Path(raw_root).resolve(strict=True)
                except (OSError, TypeError) as exc:
                    raise PremiereBridgeError("A Premiere restore SOURCE root is unavailable.") from exc
                if (
                    not root.is_dir()
                    or root == Path(root.anchor)
                    or root == self.output_root
                    or root.is_relative_to(self.output_root)
                    or self.output_root.is_relative_to(root)
                ):
                    raise PremiereBridgeError("Premiere restore SOURCE and OUTPUT roots must be separate safe directories.")
                if root not in roots:
                    roots.append(root)
        return self._enqueue_import_xml(
            raw_path,
            allowed_source_root=allowed_root,
            allowed_source_roots=tuple(roots) if roots else None,
            desktop_confirmed=True,
        )

    def _enqueue_import_xml(
        self,
        raw_path: str,
        *,
        allowed_source_root: Path | None = None,
        allowed_source_roots: tuple[Path, ...] | None = None,
        desktop_confirmed: bool = False,
        receipt_id: str | None = None,
    ) -> dict[str, Any]:
        candidate = Path(raw_path).resolve(strict=True)
        if not candidate.is_relative_to(self.output_root):
            raise PremiereBridgeError("XML faqat tasdiqlangan output papkasidan bo'lishi mumkin.")
        if candidate.suffix.casefold() != ".xml" or not candidate.is_file():
            raise PremiereBridgeError("Import uchun mavjud XML fayl talab qilinadi.")
        if candidate.stat().st_size > self.MAX_XML_BYTES:
            raise PremiereBridgeError("XML file exceeds the 16 MB safety limit.")
        try:
            xml_bytes = candidate.read_bytes()
            root = ET.fromstring(xml_bytes)
        except ET.ParseError as exc:
            raise PremiereBridgeError("XML sintaksisi noto'g'ri.") from exc
        if root.tag != "xmeml" or root.find("sequence") is None:
            raise PremiereBridgeError("Fayl Premiere uchun FCP7 sequence XML emas.")
        for file_node in root.findall(".//file"):
            raw_uri = file_node.findtext("pathurl")
            if not raw_uri:
                raise PremiereBridgeError("XML media reference pathurl maydoni yo'q.")
            parsed = urlparse(raw_uri)
            if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
                raise PremiereBridgeError("XML faqat lokal file:// media manzillarini ishlatishi mumkin.")
            decoded = url2pathname(unquote(parsed.path))
            if len(decoded) >= 4 and decoded[0] in ("/", "\\\\") and decoded[2:4] == ":\\\\":
                decoded = decoded[1:]
            try:
                media_path = Path(decoded).resolve(strict=True)
            except OSError as exc:
                raise PremiereBridgeError("XML ichidagi source media topilmadi.") from exc
            if not media_path.is_file():
                raise PremiereBridgeError("XML source media regular file emas.")
            approved_roots = allowed_source_roots
            if approved_roots is None:
                source_root = allowed_source_root or self.source_root
                approved_roots = (source_root,) if source_root is not None else None
            if approved_roots is not None and not any(
                media_path.is_relative_to(root) for root in approved_roots
            ):
                raise PremiereBridgeError("XML source media configured SOURCE roots tashqarisida.")
        if receipt_id is not None and (
            not desktop_confirmed or not re.fullmatch(r"[a-f0-9]{32}", receipt_id)
        ):
            raise PremiereBridgeError("Invalid Desktop authorization receipt.")
        authorization_receipt = receipt_id or (uuid.uuid4().hex if desktop_confirmed else None)
        command_id = uuid.uuid4().hex
        xml_sha256 = hashlib.sha256(xml_bytes).hexdigest()
        command = {
            "id": command_id,
            "action": "import_xml",
            "path": str(candidate),
            "xml_sha256": xml_sha256,
            "confirmation_required": not desktop_confirmed,
        }
        if desktop_confirmed:
            if authorization_receipt is None:
                raise PremiereBridgeError("Desktop authorization receipt was not created.")
            command["user_confirmed"] = True
            command["receipt_id"] = authorization_receipt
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
                self._sequence_snapshots.pop(oldest_id, None)
                self._delivered_commands.discard(oldest_id)

    def record_sequence_snapshot(
        self, command_id: str, snapshot: Any
    ) -> dict[str, Any]:
        """Accept a read-only snapshot only after this exact import succeeded."""
        with self._lock:
            command = self._commands_by_id.get(command_id)
            result = self._results.get(command_id)
            if command is None or result is None or result.get("ok") is not True:
                raise PremiereBridgeError(
                    "Read-only QC requires a successfully completed import command."
                )
            receipt_id = command.get("receipt_id")
            receipt = self._preflight_receipts.get(str(receipt_id))
            if receipt is None:
                raise PremiereBridgeError("The import preflight receipt is unavailable.")
            if command_id in self._sequence_snapshots:
                raise PremiereBridgeError("A sequence QC snapshot already exists for this import.")
            command_copy = dict(command)
            receipt_copy = dict(receipt)

        try:
            bound = bind_sequence_snapshot(
                command=command_copy, receipt=receipt_copy, snapshot=snapshot
            )
            xml_path = Path(str(command_copy.get("path", ""))).resolve(strict=True)
            if not xml_path.is_relative_to(self.output_root) or not xml_path.is_file():
                raise PremiereBridgeError("QC XML must remain inside the approved OUTPUT root.")
            if xml_path.stat().st_size > self.MAX_XML_BYTES:
                raise PremiereBridgeError("QC XML exceeds the configured size limit.")
            xml_bytes = xml_path.read_bytes()
            xml_digest = hashlib.sha256(xml_bytes).hexdigest()
            if xml_digest != receipt_copy.get("xml_sha256"):
                raise PremiereBridgeError("QC XML hash differs from the confirmed handoff receipt.")
            qc_receipt = compare_snapshot_to_handoff_xml(
                xml_text=xml_bytes.decode("utf-8"), snapshot=snapshot,
                command_id=command_id, receipt_id=str(receipt_id),
                xml_sha256=xml_digest,
            )
            bound["post_import_qc"] = qc_receipt
        except (PremiereQcError, OSError, UnicodeDecodeError, ValueError) as exc:
            raise PremiereBridgeError(f"Sequence QC rejected: {exc}") from exc

        with self._lock:
            if command_id in self._sequence_snapshots:
                raise PremiereBridgeError("A sequence QC snapshot already exists for this import.")
            current_result = self._results.get(command_id)
            if current_result is None or current_result.get("ok") is not True:
                raise PremiereBridgeError("Import completion state changed before QC was stored.")
            self._sequence_snapshots[command_id] = bound
            return dict(bound)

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
