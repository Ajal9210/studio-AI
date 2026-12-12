"""``manifest`` uchun testlar — SHA-256 manifest hayot sikli.

Sikl: ``begin`` (boshlang'ich holat) → ``checkpoint`` (oraliq) → ``end``
(yakuniy). Har bir qadam output'ga dalil yozadi, manbaga tegmaydi.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from wedding_editor.core.errors import AccessDeniedError, ConfigError, SourceIntegrityError
from wedding_editor.core.manifest import (
    ManifestSession,
    latest_run_dir,
    load_manifest,
    new_run_dir,
    verify_run,
)
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import SafeWriter


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    src = tmp_path / "manba"
    out = tmp_path / "output"
    src.mkdir()
    out.mkdir()
    (src / "a.txt").write_bytes(b"AAA")
    (src / "b.bin").write_bytes(b"BBB")
    return src, out


@pytest.fixture
def session(layout: tuple[Path, Path]) -> ManifestSession:
    src, out = layout
    policy = build_policy(sources=[src], output_root=out)
    writer = SafeWriter(out / "run-test")
    writer.ensure_root()
    paths = tuple(sorted(path for path in src.rglob("*") if path.is_file()))
    return ManifestSession(policy=policy, writer=writer, paths=paths)


class TestRunDirectory:
    def test_name_uses_timestamp(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        run = new_run_dir(out, now=datetime(2026, 11, 13, 10, 12, 3))

        assert run == out / "run-20261113-101203"

    def test_collision_gets_suffix(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        moment = datetime(2026, 11, 13, 10, 12, 3)
        first = new_run_dir(out, now=moment)
        first.mkdir()

        assert new_run_dir(out, now=moment) == out / "run-20261113-101203-2"

    def test_latest_run_dir_is_newest(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        older = out / "run-20260101-000000"
        newer = out / "run-20260101-000001"
        older.mkdir()
        newer.mkdir()

        assert latest_run_dir(out) == newer

    def test_latest_run_dir_returns_none_when_empty(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        assert latest_run_dir(out) is None


class TestSession:
    def test_begin_writes_manifest(self, session: ManifestSession) -> None:
        manifest = session.begin()

        path = session.writer.path("manifest.begin.json")
        assert path.is_file()
        assert len(manifest) == 2
        assert load_manifest(path).diff(manifest).is_clean

    def test_checkpoint_is_clean_when_untouched(self, session: ManifestSession) -> None:
        session.begin()

        assert session.checkpoint().is_clean

    def test_checkpoint_detects_change(
        self, session: ManifestSession, layout: tuple[Path, Path]
    ) -> None:
        src, _ = layout
        session.begin()
        (src / "a.txt").write_bytes(b"ZZZ")

        with pytest.raises(SourceIntegrityError):
            session.checkpoint()

    def test_checkpoint_detects_same_size_rewrite_with_restored_mtime(
        self, session: ManifestSession, layout: tuple[Path, Path]
    ) -> None:
        import os

        src, _ = layout
        session.begin()
        target = src / "a.txt"
        stat = target.stat()
        target.write_bytes(b"CCC")
        os.utime(target, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        with pytest.raises(SourceIntegrityError):
            session.checkpoint()

    def test_end_writes_evidence(self, session: ManifestSession) -> None:
        session.begin()
        diff = session.end()

        assert diff.is_clean
        assert session.writer.path("manifest.end.json").is_file()
        payload = json.loads(session.writer.path("manifest.diff.json").read_text(encoding="utf-8"))
        assert payload["clean"] is True

    def test_end_detects_change_and_keeps_evidence(
        self, session: ManifestSession, layout: tuple[Path, Path]
    ) -> None:
        src, _ = layout
        session.begin()
        (src / "a.txt").write_bytes(b"ZZZ")

        with pytest.raises(SourceIntegrityError):
            session.end()

        assert session.writer.path("manifest.end.json").is_file()
        payload = json.loads(session.writer.path("manifest.diff.json").read_text(encoding="utf-8"))
        assert payload["clean"] is False
        assert payload["modified"]

    def test_session_rejects_non_source_path(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)
        writer = SafeWriter(out / "run-x")
        writer.ensure_root()
        stranger = out / "edl.json"
        stranger.write_text("{}", encoding="utf-8")

        session = ManifestSession(policy=policy, writer=writer, paths=(stranger,))

        with pytest.raises(AccessDeniedError):
            session.begin()

    def test_missing_source_file_raises(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)
        writer = SafeWriter(out / "run-y")
        writer.ensure_root()
        session = ManifestSession(policy=policy, writer=writer, paths=(src / "yoq.MP4",))

        with pytest.raises(SourceIntegrityError):
            session.begin()

    def test_dry_run_writes_nothing(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)
        writer = SafeWriter(out / "run-dry", dry_run=True)
        session = ManifestSession(
            policy=policy,
            writer=writer,
            paths=(src / "a.txt",),
        )

        manifest = session.begin()

        assert len(manifest) == 1
        assert not (out / "run-dry").exists()
        assert [record.kind for record in writer.records] == ["write"]


class TestVerifyRun:
    def test_clean_run_is_clean(self, session: ManifestSession) -> None:
        session.begin()

        assert verify_run(session.writer.root).is_clean

    def test_modified_file_is_reported(
        self, session: ManifestSession, layout: tuple[Path, Path]
    ) -> None:
        src, _ = layout
        session.begin()
        (src / "a.txt").write_bytes(b"ZZZ")

        diff = verify_run(session.writer.root)

        assert not diff.is_clean
        assert str(src / "a.txt") in diff.modified

    def test_missing_manifest_raises(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        run = out / "run-bosh"
        run.mkdir()

        with pytest.raises(ConfigError):
            verify_run(run)
