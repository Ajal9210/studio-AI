"""``safe_io`` uchun unit testlar — xavfsizlik qoidalari buzilmasligini tekshiradi.

Bu testlar loyihaning eng muhim kafolati: **manba fayllarga hech qachon yozilmaydi**
va **output ildizidan tashqariga chiqib bo'lmaydi**.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from wedding_editor.core.errors import SourceIntegrityError, WriteDeniedError
from wedding_editor.core.safe_io import (
    SafeWriter,
    SourceManifest,
    digest_file,
    sha256_file,
)


@pytest.fixture
def writer(tmp_path: Path) -> SafeWriter:
    root = tmp_path / "out"
    root.mkdir()
    return SafeWriter(root)


class TestContainment:
    def test_relative_write_succeeds(self, writer: SafeWriter) -> None:
        target = writer.write_text("a/b.txt", "salom")
        assert target.read_text(encoding="utf-8") == "salom"
        assert target.is_relative_to(writer.root)

    def test_absolute_path_is_denied(self, writer: SafeWriter) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text(Path("C:/Windows/evil.txt"), "x")

    def test_parent_traversal_is_denied(self, writer: SafeWriter) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text("../escape.txt", "x")

    def test_nested_traversal_is_denied(self, writer: SafeWriter) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text("a/../../escape.txt", "x")

    def test_root_itself_cannot_be_a_file(self, writer: SafeWriter) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text(".", "x")


class TestWindowsAttacks:
    """Windows'ga xos chetlab o'tish urinishlari — barchasi rad etilishi shart."""

    @pytest.mark.parametrize(
        "attack",
        [
            "x.txt:evil",  # NTFS Alternate Data Stream
            "a/b:c",
            "x.txt.",  # Win32 oxirgi nuqtani tashlab yuboradi
            "x.txt ",
            "CON",  # qurilma nomi
            "con.txt",
            "NUL",
            "COM1.log",
            "a\x00b",  # control char
        ],
    )
    def test_attack_is_denied(self, writer: SafeWriter, attack: str) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text(attack, "zarar")

    def test_ads_probe_writes_nothing(self, writer: SafeWriter, tmp_path: Path) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text("x.txt:evil", "zarar")

        assert list(writer.root.iterdir()) == []
        assert not (tmp_path / "x.txt").exists()

    def test_nothing_escapes_the_root(self, writer: SafeWriter, tmp_path: Path) -> None:
        with pytest.raises(WriteDeniedError):
            writer.write_text("../escape.txt", "x")

        assert not (tmp_path / "escape.txt").exists()
        assert list(writer.root.iterdir()) == []


class TestNoOverwrite:
    def test_existing_file_is_not_overwritten(self, writer: SafeWriter) -> None:
        writer.write_text("x.txt", "birinchi")
        with pytest.raises(WriteDeniedError):
            writer.write_text("x.txt", "ikkinchi")
        assert writer.path("x.txt").read_text(encoding="utf-8") == "birinchi"

    def test_overwrite_requires_explicit_flag(self, writer: SafeWriter) -> None:
        writer.write_text("x.txt", "birinchi")
        writer.write_text("x.txt", "ikkinchi", overwrite=True)
        assert writer.path("x.txt").read_text(encoding="utf-8") == "ikkinchi"


class TestHelpers:
    def test_exists_reports_state(self, writer: SafeWriter) -> None:
        assert writer.exists("a.txt") is False
        writer.write_text("a.txt", "x")
        assert writer.exists("a.txt") is True

    def test_ensure_root_creates_parents(self, tmp_path: Path) -> None:
        root = tmp_path / "out" / "run-1"
        candidate = SafeWriter(root)

        assert candidate.ensure_root() == candidate.root
        assert candidate.root.is_dir()

    def test_ensure_root_fresh_rejects_existing(self, tmp_path: Path) -> None:
        root = tmp_path / "out"
        root.mkdir()

        with pytest.raises(FileExistsError):
            SafeWriter(root).ensure_root(fresh=True)

    def test_ensure_root_dry_run_creates_nothing(self, tmp_path: Path) -> None:
        root = tmp_path / "out" / "run-1"
        candidate = SafeWriter(root, dry_run=True)

        candidate.ensure_root()

        assert not root.exists()
        assert [record.kind for record in candidate.records] == ["mkdir"]

    def test_ensure_dir_creates_nested_directories(self, writer: SafeWriter) -> None:
        target = writer.ensure_dir("analysis/raw")

        assert target.is_dir()
        assert target.is_relative_to(writer.root)

    def test_dry_run_property(self, writer: SafeWriter) -> None:
        assert writer.dry_run is False


@pytest.mark.skipif(os.name != "nt", reason="NTFS junction faqat Windows'da")
class TestJunctionEscape:
    def test_junction_outside_root_is_denied(self, writer: SafeWriter, tmp_path: Path) -> None:
        outside = tmp_path / "outside"
        outside.mkdir()
        link = writer.root / "link"
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip(f"junction yaratilmadi: {result.stderr.strip()}")

        with pytest.raises(WriteDeniedError):
            writer.write_text("link/evil.txt", "x")

        assert not (outside / "evil.txt").exists()


class TestAppendLine:
    def test_append_preserves_existing_content(self, writer: SafeWriter) -> None:
        writer.append_line("audit/log.jsonl", "birinchi")
        writer.append_line("audit/log.jsonl", "ikkinchi")

        text = writer.path("audit/log.jsonl").read_text(encoding="utf-8")
        assert text.splitlines() == ["birinchi", "ikkinchi"]

    def test_append_rejects_embedded_newline(self, writer: SafeWriter) -> None:
        with pytest.raises(WriteDeniedError):
            writer.append_line("audit/log.jsonl", "yaxshi\nyomon")

    def test_append_dry_run_records_only(self, tmp_path: Path) -> None:
        writer = SafeWriter(tmp_path / "out", dry_run=True)

        writer.append_line("audit/log.jsonl", "x")

        assert not (tmp_path / "out").exists()
        assert [record.kind for record in writer.records] == ["write"]


class TestDryRun:
    def test_dry_run_creates_nothing(self, tmp_path: Path) -> None:
        root = tmp_path / "out"
        root.mkdir()
        writer = SafeWriter(root, dry_run=True)

        writer.ensure_dir("analysis")
        writer.write_text("analysis/a.json", "{}")
        writer.write_json("analysis/b.json", {"x": 1})

        assert list(root.iterdir()) == []
        assert [r.kind for r in writer.records] == ["mkdir", "write", "write"]
        assert writer.records[1].bytes == 2


class TestForbiddenOperations:
    @pytest.mark.parametrize("operation", ["delete", "rename", "move"])
    def test_destructive_operations_do_not_exist(self, writer: SafeWriter, operation: str) -> None:
        with pytest.raises(NotImplementedError):
            getattr(writer, operation)("anything")


class TestJson:
    def test_json_roundtrip_preserves_non_ascii(self, writer: SafeWriter) -> None:
        payload = {"ism": "Nargiza ❤️ Dilshod", "sana": "12.03.2016", "qiymat": 42}
        writer.write_json("meta.json", payload)

        raw = writer.path("meta.json").read_text(encoding="utf-8")
        assert "Nargiza" in raw  # ASCII escape emas
        assert json.loads(raw) == payload


class TestHashing:
    def test_sha256_known_vector(self, tmp_path: Path) -> None:
        sample = tmp_path / "s.bin"
        sample.write_bytes(b"hello")
        assert (
            sha256_file(sample)
            == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        )


class TestManifest:
    def test_clean_manifest_has_no_diff(self, tmp_path: Path) -> None:
        a = tmp_path / "a.mov"
        a.write_bytes(b"AAA")
        before = SourceManifest.build([a])
        after = SourceManifest.build([a])

        assert before.diff(after).is_clean
        before.assert_unchanged(after)  # xato ko'tarmaydi

    def test_modified_file_is_detected(self, tmp_path: Path) -> None:
        a = tmp_path / "a.mov"
        a.write_bytes(b"AAA")
        before = SourceManifest.build([a])

        a.write_bytes(b"BBB")  # tashqi o'zgarish simulyatsiyasi
        after = SourceManifest.build([a])

        diff = before.diff(after)
        assert not diff.is_clean
        assert str(a) in diff.modified
        with pytest.raises(SourceIntegrityError):
            before.assert_unchanged(after)

    def test_json_roundtrip(self, tmp_path: Path) -> None:
        a = tmp_path / "a.mov"
        a.write_bytes(b"AAA")
        manifest = SourceManifest.build([a])

        restored = SourceManifest.from_dict(manifest.to_dict())

        assert len(restored) == len(manifest)
        assert restored.diff(manifest).is_clean

    def test_unknown_schema_is_rejected(self) -> None:
        with pytest.raises(SourceIntegrityError):
            SourceManifest.from_dict({"schema": "boshqa/9", "entries": []})

    def test_digest_records_size_and_hash(self, tmp_path: Path) -> None:
        a = tmp_path / "a.bin"
        a.write_bytes(b"12345")
        digest = digest_file(a)
        assert digest.size == 5
        assert len(digest.sha256) == 64
