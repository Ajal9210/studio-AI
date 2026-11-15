"""``audit`` uchun testlar — o'zgarmas, hash-zanjirli amal tarixi.

Asosiy kafolat: har bir yozuv oldingi yozuvning hash'iga bog'langan. Bitta
satr o'chirilsa, tahrirlansa yoki o'rni almashtirilsa — zanjir uziladi va
``AuditIntegrityError`` ko'tariladi.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from wedding_editor.core.audit import (
    AUDIT_RELATIVE,
    AuditLog,
    verify_chain,
)
from wedding_editor.core.errors import AuditIntegrityError, ConfigError
from wedding_editor.core.safe_io import SafeWriter


@pytest.fixture
def writer(tmp_path: Path) -> SafeWriter:
    root = tmp_path / "out" / "run-1"
    candidate = SafeWriter(root)
    candidate.ensure_root()
    return candidate


@pytest.fixture
def log(writer: SafeWriter) -> AuditLog:
    return AuditLog(writer, policy_id="p-test")


def _lines(writer: SafeWriter) -> list[dict[str, object]]:
    text = writer.path(AUDIT_RELATIVE).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


class TestAppend:
    def test_first_entry_has_no_previous_hash(self, log: AuditLog, writer: SafeWriter) -> None:
        entry = log.record("source.read", paths=["a.MP4"])

        assert entry.seq == 1
        assert entry.prev == ""
        assert len(entry.hash) == 64
        payload = _lines(writer)
        assert len(payload) == 1
        assert payload[0]["seq"] == 1
        assert payload[0]["prev"] == ""

    def test_entries_are_chained(self, log: AuditLog, writer: SafeWriter) -> None:
        first = log.record("source.read", paths=["a.MP4"])
        second = log.record("source.read", paths=["b.MP4"])

        assert second.seq == 2
        assert second.prev == first.hash
        payload = _lines(writer)
        assert payload[1]["prev"] == payload[0]["hash"]

    def test_metadata_and_sha_are_stored(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record(
            "manifest.begin",
            paths=["a.MP4"],
            sha256="f" * 64,
            meta={"count": 2},
        )

        payload = _lines(writer)[0]
        assert payload["sha256"] == "f" * 64
        assert payload["meta"] == {"count": 2}
        assert payload["policy"] == "p-test"

    def test_dry_run_writes_nothing(self, tmp_path: Path) -> None:
        writer = SafeWriter(tmp_path / "out" / "run-dry", dry_run=True)
        log = AuditLog(writer, policy_id="p")

        log.record("source.read", paths=["a.MP4"])

        assert not (tmp_path / "out" / "run-dry").exists()
        assert [record.kind for record in writer.records] == ["write"]

    def test_resume_continues_chain(self, writer: SafeWriter) -> None:
        first_log = AuditLog(writer, policy_id="p")
        first = first_log.record("source.read")

        second_log = AuditLog(writer, policy_id="p")
        second = second_log.record("source.read")

        assert second.seq == 2
        assert second.prev == first.hash

    def test_resume_rejects_tampered_chain(self, writer: SafeWriter) -> None:
        log = AuditLog(writer, policy_id="p")
        log.record("source.read")
        path = writer.path(AUDIT_RELATIVE)
        data = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        data["op"] = "source.delete"
        path.write_text(json.dumps(data) + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            AuditLog(writer, policy_id="p")


class TestVerify:
    def test_clean_chain(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read", paths=["a.MP4"])
        log.record("source.read", paths=["b.MP4"])

        report = verify_chain(writer.path(AUDIT_RELATIVE))

        assert report.entries == 2
        assert len(report.last_hash) == 64

    def test_empty_file_is_clean(self, writer: SafeWriter) -> None:
        path = writer.path(AUDIT_RELATIVE)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")

        report = verify_chain(path)

        assert report.entries == 0
        assert report.last_hash == ""

    def test_missing_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError):
            verify_chain(tmp_path / "yoq.jsonl")

    def test_modified_entry_is_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read", paths=["a.MP4"])
        path = writer.path(AUDIT_RELATIVE)
        data = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        data["op"] = "source.delete"
        path.write_text(json.dumps(data) + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)

    def test_deleted_line_is_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read")
        log.record("source.read")
        path = writer.path(AUDIT_RELATIVE)
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text(lines[1] + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)

    def test_reordered_lines_are_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read", paths=["a.MP4"])
        log.record("source.read", paths=["b.MP4"])
        path = writer.path(AUDIT_RELATIVE)
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)

    def test_broken_json_is_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read")
        path = writer.path(AUDIT_RELATIVE)
        path.write_text("{buzilgan\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)

    def test_blank_line_is_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read")
        path = writer.path(AUDIT_RELATIVE)
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)

    def test_sequence_gap_is_detected(self, log: AuditLog, writer: SafeWriter) -> None:
        log.record("source.read")
        path = writer.path(AUDIT_RELATIVE)
        data = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
        data["seq"] = 5
        path.write_text(json.dumps(data) + "\n", encoding="utf-8")

        with pytest.raises(AuditIntegrityError):
            verify_chain(path)
