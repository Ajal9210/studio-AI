"""Stdlib-only synthetic HTTP lifecycle test for the verified Premiere handoff."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from wedding_editor.premiere_bridge import PremiereBridge  # noqa: E402


class BridgeHttpE2ETests(unittest.TestCase):
    def _request(self, base: str, token: str, method: str, route: str, payload=None):
        headers = {"Authorization": "Bearer " + token}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            base + route, data=data, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=3) as response:
                body = response.read()
                return response.status, json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return exc.code, json.loads(body) if body else None

    def test_preflight_confirm_poll_and_result_are_separate_gates(self):
        with tempfile.TemporaryDirectory(prefix="studio-ai-bridge-e2e-") as temp:
            root = Path(temp)
            source = root / "SOURCE"
            output = root / "OUTPUT"
            package = output / "handoff"
            (source / "CAM_A").mkdir(parents=True)
            (source / "CAM_B").mkdir(parents=True)
            package.mkdir(parents=True)
            media_a = source / "CAM_A" / "a.mp4"
            media_b = source / "CAM_B" / "b.mp4"
            media_a.write_bytes(b"synthetic-camera-A")
            media_b.write_bytes(b"synthetic-camera-B")
            source_hashes = {
                media_a: hashlib.sha256(media_a.read_bytes()).hexdigest(),
                media_b: hashlib.sha256(media_b.read_bytes()).hexdigest(),
            }

            xml = package / "timeline.xml"
            xml.write_text(
                '<?xml version="1.0"?><xmeml version="5"><sequence><name>Test</name>'
                "<media><video><track><clipitem id='a'><file id='fa'><pathurl>"
                + media_a.as_uri()
                + "</pathurl></file></clipitem></track><track><clipitem id='b'>"
                "<file id='fb'><pathurl>"
                + media_b.as_uri()
                + "</pathurl></file></clipitem></track></video></media></sequence></xmeml>",
                encoding="utf-8",
            )
            xml_hash = hashlib.sha256(xml.read_bytes()).hexdigest()
            manifest = package / "handoff.json"
            manifest.write_text(
                json.dumps({
                    "schema": "studio-ai-premiere-handoff/1",
                    "status": "ready_for_user_review",
                    "source_policy": "read_only",
                    "automatic_import": False,
                    "import_requires_user_confirmation": True,
                    "xml_file": "timeline.xml",
                    "xml_sha256": xml_hash,
                    "sync_map_sha256": "a" * 64,
                    "media": [
                        {"media_id": "cam-a", "relative_path": "CAM_A/a.mp4",
                         "size_bytes": media_a.stat().st_size, "sha256": source_hashes[media_a]},
                        {"media_id": "cam-b", "relative_path": "CAM_B/b.mp4",
                         "size_bytes": media_b.stat().st_size, "sha256": source_hashes[media_b]},
                    ],
                }),
                encoding="utf-8",
            )

            token = "synthetic-e2e-token"
            bridge = PremiereBridge(output, source_root=source, token=token)
            host, port = bridge.start(port=0)
            base = f"http://{host}:{port}"
            try:
                # Raw XML import bypass is rejected.
                status, body = self._request(
                    base, token, "POST", "/command", {"path": str(xml)}
                )
                self.assertEqual(status, 400)
                self.assertIn("Direct XML import is disabled", body["error"])

                # Preflight creates a non-authorizing receipt only.
                status, body = self._request(
                    base, token, "POST", "/preflight", {"manifest_path": str(manifest)}
                )
                self.assertEqual(status, 200)
                receipt = body["receipt"]
                self.assertFalse(receipt["import_authorized"])
                self.assertFalse(receipt["bridge_command_queued"])
                status, body = self._request(
                    base, token, "GET", "/next"
                )
                self.assertEqual(status, 200)
                self.assertIsNone(body["command"])

                # False confirmation is rejected and cannot queue an import.
                status, body = self._request(
                    base, token, "POST", "/confirm/" + receipt["receipt_id"],
                    {"confirmed": False},
                )
                self.assertEqual(status, 400)
                status, body = self._request(base, token, "GET", "/next")
                self.assertIsNone(body["command"])

                # Explicit confirmation queues a receipt-bound command.
                status, body = self._request(
                    base, token, "POST", "/confirm/" + receipt["receipt_id"],
                    {"confirmed": True},
                )
                self.assertEqual(status, 202)
                command = body["command"]
                self.assertTrue(command["user_confirmed"])
                self.assertFalse(command["confirmation_required"])
                self.assertEqual(command["receipt_id"], receipt["receipt_id"])

                status, body = self._request(base, token, "GET", "/next")
                self.assertEqual(status, 200)
                self.assertEqual(body["command"]["id"], command["id"])

                # QC is rejected until the exact import command has a successful result.
                synthetic_snapshot = {
                    "schema": "studio-ai-premiere-sequence-snapshot/1",
                    "status": "read",
                    "read_only": True,
                    "project_modified": False,
                    "source_media_modified": False,
                    "sequence": {
                        "name": "Synthetic E2E sequence",
                        "sequence_id": "synthetic-sequence",
                        "timebase_ticks": "8467200000",
                        "fps_estimate": 30.0,
                        "frame_width": "1920",
                        "frame_height": "1080",
                    },
                    "video_tracks": [{
                        "index": 0, "clip_count": 1, "clips": [{
                            "name": "Synthetic clip", "start_seconds": 0.0,
                            "end_seconds": 5.0, "in_seconds": 0.0,
                            "out_seconds": 5.0, "media_name": "a.mp4",
                            "media_path": str(media_a),
                        }],
                    }],
                    "audio_tracks": [{"index": 0, "clip_count": 0, "clips": []}],
                }
                status, body = self._request(
                    base, token, "POST", "/qc/" + command["id"],
                    {"snapshot": synthetic_snapshot},
                )
                self.assertEqual(status, 400)
                self.assertIn("successfully completed import", body["error"])

                # Synthetic CEP host result is recorded; Premiere is never launched.
                status, body = self._request(
                    base, token, "POST", "/result/" + command["id"],
                    {"ok": True, "message": "Synthetic CEP host accepted command."},
                )
                self.assertEqual(status, 200)
                self.assertTrue(body["ok"])

                # A user-triggered synthetic snapshot is now bound to the completed import.
                status, body = self._request(
                    base, token, "POST", "/qc/" + command["id"],
                    {"snapshot": synthetic_snapshot},
                )
                self.assertEqual(status, 201)
                qc = body["qc"]
                self.assertEqual(qc["import_binding"]["command_id"], command["id"])
                self.assertEqual(qc["import_binding"]["receipt_id"], receipt["receipt_id"])
                self.assertEqual(qc["import_binding"]["handoff_xml_sha256"], xml_hash)
                status, body = self._request(base, token, "GET", "/qc/" + command["id"])
                self.assertEqual(status, 200)
                self.assertEqual(body["qc"]["status"], "snapshot_valid")
                self.assertEqual(body["qc"]["post_import_qc"]["schema"],
                                 "studio-ai-premiere-post-import-qc/1")
                self.assertEqual(body["qc"]["post_import_qc"]["status"], "fail")
                self.assertEqual(
                    body["qc"]["post_import_qc"]["command_id"], command["id"]
                )

                # Original source bytes and output XML remain unchanged.
                for path, digest in source_hashes.items():
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
                self.assertEqual(hashlib.sha256(xml.read_bytes()).hexdigest(), xml_hash)
            finally:
                bridge.stop()


if __name__ == "__main__":
    unittest.main()
