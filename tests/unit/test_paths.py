"""``paths`` uchun testlar — Windows yo'l tuzoqlariga qarshi himoya.

Bu testlar ``SafeWriter`` dan **mustaqil**: yo'l validatsiyasi alohida funksiya
sifatida sinaladi, shuning uchun himoya boshqa modullarda ham qayta ishlatiladi.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from wedding_editor.core.errors import WriteDeniedError
from wedding_editor.core.paths import (
    is_drive_root,
    normalize_path,
    overlaps,
    validate_relative,
)

# Har biri Windows'da haqiqiy xavf: ADS, qurilma nomi, Win32 normalizatsiyasi,
# UNC/`\\?\` prefiksi, root'dan chiqish.
ATTACKS = [
    "x.txt:evil",
    "a/b:c",
    "x.txt.",
    "x.txt ",
    "CON",
    "con.txt",
    "NUL",
    "COM1.log",
    "LPT9",
    "a\x00b",
    "a*b",
    "a?b",
    "a|b",
    "a<b",
    'a"b',
    "C:relative",
    r"\\?\C:\x.txt",
    r"\\server\share\x.txt",
    "../escape.txt",
    "..\\escape.txt",
    "a/../../escape.txt",
    "",
    ".",
    "..",
]


@pytest.mark.parametrize("attack", ATTACKS)
def test_attack_is_denied(attack: str) -> None:
    with pytest.raises(WriteDeniedError):
        validate_relative(attack)


@pytest.mark.parametrize(
    "relative",
    ["a.txt", "a/b/c.json", ".hidden", "Nargiza_12.03.2016/x.mp4", "a..b", "run-2026"],
)
def test_legit_relative_path_passes(relative: str) -> None:
    assert validate_relative(relative) == Path(relative).parts


def test_drive_absolute_path_is_denied() -> None:
    with pytest.raises(WriteDeniedError):
        validate_relative(Path("C:/Windows/evil.txt"))


class TestNormalize:
    def test_is_absolute_and_normalized(self, tmp_path: Path) -> None:
        assert normalize_path(tmp_path).is_absolute()

    @pytest.mark.skipif(os.name != "nt", reason="Windows case-insensitivity")
    def test_case_is_folded_on_windows(self) -> None:
        assert normalize_path("A.TXT") == normalize_path("a.txt")


class TestDriveRoot:
    def test_drive_root_is_detected(self, tmp_path: Path) -> None:
        assert is_drive_root(Path(tmp_path.anchor)) is True

    def test_regular_directory_is_not_root(self, tmp_path: Path) -> None:
        assert is_drive_root(tmp_path) is False


class TestOverlaps:
    def test_same_path_overlaps(self, tmp_path: Path) -> None:
        assert overlaps(tmp_path, tmp_path) is True

    def test_child_overlaps_parent(self, tmp_path: Path) -> None:
        assert overlaps(tmp_path / "a" / "b", tmp_path) is True
        assert overlaps(tmp_path, tmp_path / "a" / "b") is True

    def test_siblings_do_not_overlap(self, tmp_path: Path) -> None:
        assert overlaps(tmp_path / "a", tmp_path / "b") is False


_ALPHABET = 'abcABC019._- \\/:*?"<>|\x00\x01'


@given(st.text(alphabet=_ALPHABET, max_size=30))
@settings(max_examples=300, deadline=None)
def test_generated_path_never_escapes_root(relative: str) -> None:
    """Tasodifiy yo'l yo rad etiladi, yo ildiz ichida qoladi — uchinchisi yo'q."""
    root = normalize_path(Path.cwd())
    try:
        parts = validate_relative(relative)
        candidate = normalize_path(root.joinpath(*parts))
    except (WriteDeniedError, OSError, ValueError):
        return
    assert candidate.is_relative_to(root)
