"""V4 — pinned binar SHA-256 tekshiruvi (``pinned_tools``) uchun unit testlar.

Barcha testlar **sintetik** paket bilan ishlaydi (``tmp_path`` ichida). Real
``tools\\ffmpeg`` binarlari, asl media va B1 zaxira papkasi **ochilmaydi**.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
import yaml

from wedding_editor.core.errors import ToolIntegrityError, WriteDeniedError
from wedding_editor.core.paths import normalize_path
from wedding_editor.core.pinned_tools import PROJECT_ROOT, load_pinned_tools

FFMPEG = b"ffmpeg-synthetic-payload"
FFPROBE = b"ffprobe-synthetic-payload"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _lock_doc(*, ffmpeg: bytes = FFMPEG, ffprobe: bytes = FFPROBE) -> dict[str, object]:
    return {
        "version": "1.2.3-test",
        "source": "https://example.invalid/ffmpeg.zip",
        "pinned_at_utc": "2026-11-13",
        "binaries": {
            "ffmpeg.exe": {"size": len(ffmpeg), "sha256": _sha(ffmpeg)},
            "ffprobe.exe": {"size": len(ffprobe), "sha256": _sha(ffprobe)},
        },
    }


def _write_doc(lock: Path, doc: dict[str, object]) -> None:
    lock.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")


@pytest.fixture
def pkg(tmp_path: Path):
    root = tmp_path / "ffpkg"
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "ffmpeg.exe").write_bytes(FFMPEG)
    (bin_dir / "ffprobe.exe").write_bytes(FFPROBE)
    lock = root / "VERSION.lock"
    _write_doc(lock, _lock_doc())
    return root, bin_dir, lock


class TestLockParsing:
    def test_load_returns_declared_binaries(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        pinned = load_pinned_tools(bin_dir)
        assert pinned.names == {"ffmpeg.exe", "ffprobe.exe"}
        assert pinned.version == "1.2.3-test"

    def test_load_sets_root_and_lock_path(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        pinned = load_pinned_tools(bin_dir)
        assert pinned.root == normalize_path(bin_dir)
        assert pinned.lock_path == normalize_path(lock)

    def test_missing_lock_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        lock.unlink()
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_lock_not_mapping_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        lock.write_text("- just\n- a\n- list\n", encoding="utf-8")
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_invalid_yaml_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        lock.write_text("binaries: [unclosed\n", encoding="utf-8")
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_missing_root_key_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        del doc["version"]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_missing_binaries_section_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        del doc["binaries"]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_missing_required_binary_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        del doc["binaries"]["ffprobe.exe"]  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_missing_size_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        del doc["binaries"]["ffmpeg.exe"]["size"]  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_missing_sha256_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        del doc["binaries"]["ffmpeg.exe"]["sha256"]  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_invalid_sha256_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        doc["binaries"]["ffmpeg.exe"]["sha256"] = "not-a-hex-digest"  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_negative_size_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        doc["binaries"]["ffmpeg.exe"]["size"] = -5  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_non_integer_size_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        doc["binaries"]["ffmpeg.exe"]["size"] = "big"  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)

    def test_extra_key_in_entry_raises(self, pkg) -> None:
        _root, bin_dir, lock = pkg
        doc = _lock_doc()
        doc["binaries"]["ffmpeg.exe"]["note"] = "surprise"  # type: ignore[index]
        _write_doc(lock, doc)
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir)


class TestVerify:
    def test_verify_ok(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        load_pinned_tools(bin_dir).verify()

    def test_verify_fails_on_hash_mismatch(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        (bin_dir / "ffmpeg.exe").write_bytes(b"tampered-payload")
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir).verify()

    def test_verify_fails_on_size_mismatch(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        (bin_dir / "ffprobe.exe").write_bytes(FFPROBE + b"extra")
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir).verify()

    def test_verify_fails_when_binary_missing(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        (bin_dir / "ffmpeg.exe").unlink()
        with pytest.raises(ToolIntegrityError):
            load_pinned_tools(bin_dir).verify()

    def test_error_is_write_denied_subclass(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        assert issubclass(ToolIntegrityError, WriteDeniedError)
        (bin_dir / "ffmpeg.exe").write_bytes(b"x")
        with pytest.raises(WriteDeniedError):
            load_pinned_tools(bin_dir).verify()

    def test_binary_lookup_unknown_name_raises(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        pinned = load_pinned_tools(bin_dir)
        with pytest.raises(ToolIntegrityError):
            pinned.binary("ffplay.exe")


@pytest.mark.skipif(os.name != "nt", reason="Exclusive Win32 file handles require Windows")
class TestOpenVerified:
    def test_open_verified_yields_metadata(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        pinned = load_pinned_tools(bin_dir)
        with pinned.open_verified("ffmpeg.exe") as verified:
            assert verified.name == "ffmpeg.exe"
            assert verified.size == len(FFMPEG)
            assert verified.sha256 == _sha(FFMPEG)

    def test_open_verified_rejects_hash_mismatch(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        (bin_dir / "ffmpeg.exe").write_bytes(b"tampered-payload")
        pinned = load_pinned_tools(bin_dir)
        with pytest.raises(ToolIntegrityError), pinned.open_verified("ffmpeg.exe"):
            pass

    def test_open_verified_denies_write_while_held(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        pinned = load_pinned_tools(bin_dir)
        with pinned.open_verified("ffmpeg.exe"), pytest.raises(PermissionError):
            (bin_dir / "ffmpeg.exe").write_bytes(b"swap-attempt")

    def test_verify_rejects_symlinked_binary(self, pkg) -> None:
        _root, bin_dir, _lock = pkg
        real = bin_dir / "ffmpeg.real"
        real.write_bytes(FFMPEG)
        link = bin_dir / "ffmpeg.exe"
        link.unlink()
        link.symlink_to(real)
        pinned = load_pinned_tools(bin_dir)
        with pytest.raises(ToolIntegrityError):
            pinned.verify()


def test_default_root_uses_project_tools_bin() -> None:
    pinned = load_pinned_tools()
    assert pinned.root == normalize_path(PROJECT_ROOT / "tools" / "ffmpeg" / "bin")
    assert "ffmpeg.exe" in pinned.names
