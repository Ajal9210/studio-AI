"""``source_reader`` uchun testlar — manba faqat tekshirilgan holda o'qiladi.

Qoida: manba faylini ochishdan oldin uning SHA-256'si manifest bilan
solishtiriladi. Tekshiruvdan keyin fayl o'zgarsa ham o'qish to'xtatiladi.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from wedding_editor.core.errors import AccessDeniedError, SourceIntegrityError
from wedding_editor.core.policy import build_policy
from wedding_editor.core.safe_io import SourceManifest
from wedding_editor.core.source_reader import SourceReader


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    src = tmp_path / "manba"
    out = tmp_path / "output"
    src.mkdir()
    out.mkdir()
    return src, out


@pytest.fixture
def sample(layout: tuple[Path, Path]) -> Path:
    src, _ = layout
    path = src / "cam_a.MP4"
    path.write_bytes(b"AAA")
    return path


@pytest.fixture
def reader(layout: tuple[Path, Path]) -> SourceReader:
    src, out = layout
    return SourceReader(build_policy(sources=[src], output_root=out))


class TestCheck:
    def test_returns_digest(self, reader: SourceReader, sample: Path) -> None:
        digest = reader.check(sample)

        assert digest.size == 3
        assert len(digest.sha256) == 64

    def test_second_check_rehashes_even_when_stat_is_unchanged(
        self, reader: SourceReader, sample: Path
    ) -> None:
        first = reader.check(sample)
        stat = sample.stat()
        sample.write_bytes(b"BBB")
        os.utime(sample, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        second = reader.check(sample)
        assert first.sha256 != second.sha256

    def test_changed_file_is_rehashed(self, reader: SourceReader, sample: Path) -> None:
        before = reader.check(sample)
        sample.write_bytes(b"BBB")

        after = reader.check(sample)

        assert before.sha256 != after.sha256

    def test_force_parameter_is_supported(self, reader: SourceReader, sample: Path) -> None:
        assert reader.check(sample, force=True).sha256 == reader.check(sample).sha256

    def test_refresh_is_safe_and_idempotent(self, reader: SourceReader, sample: Path) -> None:
        reader.check(sample)
        reader.refresh()
        assert reader.check(sample).sha256


    def test_manifest_mismatch_raises(self, layout: tuple[Path, Path], sample: Path) -> None:
        src, out = layout
        manifest = SourceManifest.build([sample])
        sample.write_bytes(b"BBB")
        guarded = SourceReader(build_policy(sources=[src], output_root=out), manifest=manifest)
        with pytest.raises(SourceIntegrityError):
            guarded.check(sample)

    def test_output_path_is_rejected(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        guarded = SourceReader(build_policy(sources=[src], output_root=out))
        artifact = out / "edl.json"
        artifact.write_text("{}", encoding="utf-8")
        with pytest.raises(AccessDeniedError):
            guarded.check(artifact)

    def test_path_outside_policy_is_rejected(
        self, layout: tuple[Path, Path], tmp_path: Path
    ) -> None:
        src, out = layout
        guarded = SourceReader(build_policy(sources=[src], output_root=out))
        stranger = tmp_path / "begona.MP4"
        stranger.write_bytes(b"x")
        with pytest.raises(AccessDeniedError):
            guarded.check(stranger)


class TestRead:
    def test_open_binary_reads_content(self, reader: SourceReader, sample: Path) -> None:
        with reader.open_binary(sample) as handle:
            assert handle.read() == b"AAA"

    def test_read_bytes(self, reader: SourceReader, sample: Path) -> None:
        assert reader.read_bytes(sample) == b"AAA"

    def test_open_binary_rejects_same_size_rewrite_with_restored_mtime(
        self, layout: tuple[Path, Path], sample: Path
    ) -> None:
        src, out = layout
        manifest = SourceManifest.build([sample])
        stat = sample.stat()
        sample.write_bytes(b"BBB")
        os.utime(sample, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        guarded = SourceReader(build_policy(sources=[src], output_root=out), manifest=manifest)

        with pytest.raises(SourceIntegrityError):
            guarded.open_binary(sample)
