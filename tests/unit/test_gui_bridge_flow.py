from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from wedding_editor import gui


class _Status:
    def __init__(self) -> None:
        self.text = ""

    def configure(self, **kwargs: object) -> None:
        self.text = str(kwargs.get("text", ""))


class _Button:
    def __init__(self) -> None:
        self.state = ""

    def configure(self, **kwargs: object) -> None:
        self.state = str(kwargs.get("state", ""))


def _allow_active_license(monkeypatch) -> None:
    class Decision:
        state = "active"
        can_start_jobs = True

    class Runtime:
        def status(self):
            return Decision()

    monkeypatch.setattr(gui, "_create_license_runtime", Runtime)


def _window(policy: object) -> gui.WeddingEditorWindow:
    window = object.__new__(gui.WeddingEditorWindow)
    window.policy = policy
    window.preview_status = _Status()
    window.bridge_button = _Button()
    window.premiere_bridge = None
    window.auto_xml_path = None
    return window


def test_gui_bridge_starts_without_separate_media_folder(monkeypatch, tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    created: dict[str, object] = {}

    class FakeCredential:
        token = "test-token"

    class FakeBridge:
        def __init__(
            self,
            output_root: Path,
            *,
            source_root=None,
            token: str,
            entitlement_check=None,
            inspection_handler=None,
            version_handler=None,
        ):
            created["output"] = output_root
            created["source"] = source_root
            created["token"] = token
            created["entitlement_check"] = entitlement_check
            created["inspection_handler"] = inspection_handler
            created["version_handler"] = version_handler
            self.token = token

        def start(self) -> tuple[str, int]:
            return "127.0.0.1", 8765

    class FakeStore:
        def load_or_create(self):
            return FakeCredential()

    monkeypatch.setattr(gui, "BridgeCredentialStore", FakeStore)
    monkeypatch.setattr(gui, "PremiereBridge", FakeBridge)
    window = _window(
        SimpleNamespace(
            sources=(tmp_path / "camera-a", tmp_path / "camera-b"),
            output_root=output,
        )
    )
    window.root = SimpleNamespace(
        clipboard_clear=lambda: None,
        clipboard_append=lambda _token: None,
        after=lambda *_args: None,
    )
    shown_tokens: list[str] = []
    window._show_bridge_pairing_token = shown_tokens.append
    window.start_premiere_bridge()
    assert created["output"] == output
    assert created["source"] is None
    assert created["token"] == "test-token"
    assert shown_tokens == ["test-token"]
    assert callable(created["entitlement_check"])
    assert "Bridge ishlayapti" in window.preview_status.text

def test_gui_bridge_starts_with_the_single_configured_source(monkeypatch, tmp_path: Path) -> None:
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    output.mkdir()
    created: dict[str, object] = {}

    class FakeCredential:
        token = "test-token"

    class FakeBridge:
        def __init__(
            self,
            output_root: Path,
            *,
            source_root: Path,
            token: str,
            entitlement_check=None,
            inspection_handler=None,
            version_handler=None,
        ) -> None:
            created["entitlement_check"] = entitlement_check
            created["inspection_handler"] = inspection_handler
            created["version_handler"] = version_handler
            created["output"] = output_root
            created["source"] = source_root
            created["token"] = token
            self.token = token

        def start(self) -> tuple[str, int]:
            return "127.0.0.1", 8765

    class FakeStore:
        def load_or_create(self):
            return FakeCredential()

    monkeypatch.setattr(gui, "BridgeCredentialStore", FakeStore)
    monkeypatch.setattr(gui, "PremiereBridge", FakeBridge)
    window = _window(SimpleNamespace(sources=(source,), output_root=output))
    window.root = SimpleNamespace(
        clipboard_clear=lambda: None,
        clipboard_append=lambda _token: None,
        after=lambda *_args: None,
    )
    shown_tokens: list[str] = []
    window._show_bridge_pairing_token = shown_tokens.append
    window.start_premiere_bridge()
    assert created["output"] == output
    assert created["source"] == source
    assert created["token"] == "test-token"
    assert shown_tokens == ["test-token"]
    assert callable(created["entitlement_check"])
    assert "clipboard" in window.preview_status.text.lower()
    assert window.bridge_button.state == "disabled"


def test_gui_send_to_premiere_preflights_then_requires_confirmation(
    monkeypatch, tmp_path: Path
) -> None:
    output = tmp_path / "output"
    output.mkdir()
    manifest = output / "handoff.json"
    manifest.write_text("{}", encoding="utf-8")
    calls: list[object] = []
    receipt = {
        "receipt_id": "r" * 32,
        "media_count": 2,
        "xml_sha256": "a" * 64,
    }

    class FakeBridge:
        def preflight_package(self, path: str) -> dict[str, object]:
            calls.append(("preflight", path))
            return receipt

        def confirm_package_import(self, receipt_id: str, *, confirmed: bool) -> dict[str, str]:
            calls.append(("confirm", receipt_id, confirmed))
            return {"id": "c" * 32}

    _allow_active_license(monkeypatch)
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **_kwargs: str(manifest))
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *_args, **_kwargs: True)
    window = _window(SimpleNamespace(output_root=output))
    window.premiere_bridge = FakeBridge()
    window.send_to_premiere()
    assert calls == [
        ("preflight", str(manifest)),
        ("confirm", receipt["receipt_id"], True),
    ]
    assert "navbatga qo'shildi" in window.preview_status.text


def test_gui_cancel_does_not_queue_import(monkeypatch, tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    manifest = output / "handoff.json"
    manifest.write_text("{}", encoding="utf-8")
    calls: list[str] = []

    class FakeBridge:
        def preflight_package(self, _path: str) -> dict[str, object]:
            return {"receipt_id": "d" * 32, "media_count": 2, "xml_sha256": "b" * 64}

        def confirm_package_import(self, _receipt_id: str, *, confirmed: bool) -> dict[str, str]:
            calls.append("confirm")
            return {"id": "e" * 32}

    _allow_active_license(monkeypatch)
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **_kwargs: str(manifest))
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *_args, **_kwargs: False)
    window = _window(SimpleNamespace(output_root=output))
    window.premiere_bridge = FakeBridge()
    window.send_to_premiere()
    assert calls == []
    assert "navbatga qo'shilmadi" in window.preview_status.text



def test_premiere_analysis_worker_builds_index_then_runs_existing_pipeline(
    monkeypatch, tmp_path: Path
) -> None:
    from queue import Queue

    calls: list[object] = []
    index_path = tmp_path / "premiere-index.json"
    policy = SimpleNamespace(
        output_root=tmp_path / "output", sources=(tmp_path / "media-a", tmp_path / "media-b")
    )

    def fake_ingest(snapshot, *, config):
        calls.append(("ingest", snapshot, config))
        return index_path, policy, {"videos": 2, "photos": 0, "audio": 1, "total": 3}

    def fake_pipeline(path, *, config, policy, profile_id, sequence_name):
        calls.append(("pipeline", path, profile_id, sequence_name))
        return {
            "premiere_xml": str(tmp_path / "premiere_import.xml"),
            "source_files": 2,
            "shots": 4,
            "selected_shots": 3,
            "duration_seconds": 10.0,
            "sync_status": "completed",
            "music_included": False,
        }

    monkeypatch.setattr(gui, "build_premiere_media_index", fake_ingest)
    monkeypatch.setattr(gui, "run_auto_pipeline", fake_pipeline)
    results = Queue()
    snapshot = {"schema": "snapshot"}
    config = SimpleNamespace()
    gui.WeddingEditorWindow._premiere_sequence_auto_worker(
        snapshot, config, "wedding", results
    )

    succeeded, result = results.get_nowait()
    assert succeeded is True
    assert result["premiere_ingest_counts"]["videos"] == 2
    assert result["premiere_source"] == "active_sequence_snapshot"
    assert result["premiere_source_root"] == str(policy.sources[0])
    assert result["premiere_source_roots"] == [str(root) for root in policy.sources]
    assert calls[0] == ("ingest", snapshot, config)
    assert calls[1][0] == "pipeline"
    assert calls[1][1] == index_path
    assert calls[1][2] == "wedding"



def test_gui_queues_generated_premiere_timeline_without_manifest_picker(
    monkeypatch, tmp_path: Path
) -> None:
    output = tmp_path / "output"
    output.mkdir()
    xml = output / "premiere_import.xml"
    xml.write_text('<xmeml version="5"><sequence/></xmeml>', encoding="utf-8")
    calls: list[object] = []

    class FakeBridge:
        def queue_generated_xml_import(
            self, path: str, *, confirmed: bool, source_root=None, source_roots=None
        ):
            calls.append((path, confirmed, source_root, source_roots))
            return {"id": "f" * 32}

    _allow_active_license(monkeypatch)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        gui.filedialog,
        "askopenfilename",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("manifest picker must not open")),
    )
    window = _window(SimpleNamespace(output_root=output))
    window.premiere_bridge = FakeBridge()
    window.auto_xml_path = xml
    window.premiere_sequence_source_root = tmp_path / "media"
    window.premiere_sequence_source_roots = [tmp_path / "media-a", tmp_path / "media-b"]
    window.root = SimpleNamespace()
    window.send_to_premiere()

    assert calls == [(str(xml), True, None, [tmp_path / "media-a", tmp_path / "media-b"])]
    assert "Premiere paneli navbatiga qo'shildi" in window.preview_status.text



def test_gui_saves_manual_timeline_checkpoint_without_running_ai(tmp_path: Path) -> None:
    from wedding_editor.premiere_project_store import PremiereProjectStore
    from wedding_editor.premiere_qc import SNAPSHOT_SCHEMA

    output = tmp_path / "output"
    output.mkdir()
    window = _window(SimpleNamespace(output_root=output))
    window.config = SimpleNamespace(output_root=output)
    snapshot = {
        "schema": SNAPSHOT_SCHEMA,
        "status": "read",
        "read_only": True,
        "project_modified": False,
        "source_media_modified": False,
        "project": {"path": "C:/Project/Edit.prproj", "name": "Edit"},
        "sequence": {"name": "Timeline", "sequence_id": "sequence-1"},
        "video_tracks": [{
            "index": 0,
            "clip_count": 1,
            "clips": [{
                "name": "clip",
                "start_seconds": 0,
                "end_seconds": 2,
                "in_seconds": 0,
                "out_seconds": 2,
                "media_path": "C:/Project/Media/clip.mp4",
            }],
        }],
        "audio_tracks": [],
    }

    window._save_premiere_version(snapshot)

    history = PremiereProjectStore(output / "premiere-project-history.sqlite3")
    versions = history.list_versions(sequence_id="sequence-1")
    assert len(versions) == 1
    assert versions[0]["version_number"] == 1
    assert "versiyasi 1 lokal saqlandi" in window.preview_status.text
    assert not hasattr(window, "auto_thread")
