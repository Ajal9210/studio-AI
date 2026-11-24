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
    return window


def test_gui_bridge_starts_without_separate_media_folder(monkeypatch, tmp_path: Path) -> None:
    output = tmp_path / "output"
    output.mkdir()
    created: dict[str, object] = {}

    class FakeCredential:
        token = "test-token"

    class FakeBridge:
        def __init__(self, output_root: Path, *, source_root=None, token: str, entitlement_check=None):
            created["output"] = output_root
            created["source"] = source_root
            created["token"] = token
            created["entitlement_check"] = entitlement_check
            self.token = token

        def start(self) -> tuple[str, int]:
            return "127.0.0.1", 8765

    class FakeStore:
        def load_or_create(self):
            return FakeCredential()

    monkeypatch.setattr(gui, "BridgeCredentialStore", FakeStore)
    monkeypatch.setattr(gui, "PremiereBridge", FakeBridge)
    window = _window(SimpleNamespace(sources=(tmp_path / "camera-a", tmp_path / "camera-b"), output_root=output))
    window.root = SimpleNamespace(clipboard_clear=lambda: None, clipboard_append=lambda _token: None)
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
        ) -> None:
            created["entitlement_check"] = entitlement_check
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
