"""``policy`` uchun testlar — manba/output rollarini qat'iy ajratish.

Asosiy qoida: **manba papkasi hech qachon yozish roli bo'la olmaydi** va
output manba bilan bir santimetr ham kesishmasligi kerak.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from wedding_editor.core.errors import AccessDeniedError, ConfigError, WriteDeniedError
from wedding_editor.core.paths import normalize_path
from wedding_editor.core.policy import PathRole, ProtectionPolicy, build_policy


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    src = tmp_path / "manba"
    out = tmp_path / "output"
    src.mkdir()
    out.mkdir()
    return src, out


class TestValidLayout:
    def test_policy_normalizes_roles(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        assert policy.sources == (normalize_path(src),)
        assert policy.output_root == normalize_path(out)
        assert policy.tools_dir is None

    def test_policy_id_is_stable(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        first = build_policy(sources=[src], output_root=out)
        second = build_policy(sources=[src], output_root=out)

        assert first.policy_id == second.policy_id
        assert len(first.policy_id) == 12

    def test_policy_id_changes_with_layout(self, layout: tuple[Path, Path], tmp_path: Path) -> None:
        src, out = layout
        other = tmp_path / "boshqa"
        other.mkdir()

        assert build_policy(sources=[src], output_root=out).policy_id != (
            build_policy(sources=[other], output_root=out).policy_id
        )

    def test_duplicate_sources_are_deduped(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src, src], output_root=out)

        assert len(policy.sources) == 1

    def test_empty_sources_are_allowed(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        assert build_policy(sources=[], output_root=out).sources == ()


class TestRejectedLayouts:
    def test_output_inside_source_is_rejected(self, layout: tuple[Path, Path]) -> None:
        src, _ = layout
        with pytest.raises(ConfigError):
            build_policy(sources=[src], output_root=src / "output")

    def test_source_inside_output_is_rejected(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        nested = out / "manba"
        nested.mkdir()
        with pytest.raises(ConfigError):
            build_policy(sources=[nested], output_root=out)

    def test_same_path_is_rejected(self, layout: tuple[Path, Path]) -> None:
        src, _ = layout
        with pytest.raises(ConfigError):
            build_policy(sources=[src], output_root=src)

    def test_drive_root_output_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError):
            build_policy(sources=[], output_root=Path(tmp_path.anchor))

    def test_missing_output_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError):
            build_policy(sources=[], output_root=tmp_path / "hali_yoq")

    def test_missing_source_is_rejected(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        with pytest.raises(ConfigError):
            build_policy(sources=[out / "hali_yoq"], output_root=out)

    def test_source_that_is_a_file_is_rejected(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        file_path = out.parent / "fayl.txt"
        file_path.write_text("x", encoding="utf-8")
        with pytest.raises(ConfigError):
            build_policy(sources=[file_path], output_root=out)

    def test_tools_inside_output_is_rejected(self, layout: tuple[Path, Path]) -> None:
        _, out = layout
        tools = out / "tools"
        tools.mkdir()
        with pytest.raises(ConfigError):
            build_policy(sources=[], output_root=out, tools_dir=tools)


class TestRoles:
    def test_source_role(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        assert policy.role_of(src / "cam_a.MP4") is PathRole.SOURCE

    def test_output_role(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        assert policy.role_of(out / "plan" / "edl.json") is PathRole.OUTPUT

    def test_tools_role(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        tools = out.parent / "tools"
        tools.mkdir()
        policy = build_policy(sources=[src], output_root=out, tools_dir=tools)

        assert policy.role_of(tools / "ffmpeg.exe") is PathRole.TOOLS

    def test_unknown_path_has_no_role(self, layout: tuple[Path, Path], tmp_path: Path) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        assert policy.role_of(tmp_path / "boshqa" / "x.bin") is None

    def test_source_is_never_writable(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        with pytest.raises(WriteDeniedError):
            policy.assert_writable(src / "cam_a.MP4")

    def test_output_is_writable(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        policy.assert_writable(out / "plan.json")  # xato ko'tarmaydi

    def test_unknown_path_is_not_writable(self, layout: tuple[Path, Path], tmp_path: Path) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        with pytest.raises(WriteDeniedError):
            policy.assert_writable(tmp_path / "begona.bin")

    def test_readable_roles_are_allowed(self, layout: tuple[Path, Path]) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        for path in (src / "a.MP4", out / "edl.json"):
            policy.assert_readable(path)  # xato ko'tarmaydi

    def test_unknown_path_is_not_readable(self, layout: tuple[Path, Path], tmp_path: Path) -> None:
        src, out = layout
        policy = build_policy(sources=[src], output_root=out)

        with pytest.raises(AccessDeniedError):
            policy.assert_readable(tmp_path / "begona.MP4")

    def test_direct_construction_is_also_validated(self, layout: tuple[Path, Path]) -> None:
        src, _ = layout
        with pytest.raises(ConfigError):
            ProtectionPolicy(sources=(src,), output_root=src / "output")



def test_explicitly_selected_source_root_is_read_only(tmp_path):
    from wedding_editor.core.policy import PathRole, build_policy

    output = tmp_path / "output"
    output.mkdir()
    source = tmp_path / "camera-originals"
    source.mkdir()
    initial = build_policy(sources=(), output_root=output)
    updated = initial.with_source_root(source)
    assert updated.role_of(source) is PathRole.SOURCE
    assert updated.role_of(source / "clip.mp4") is PathRole.SOURCE
    with pytest.raises(Exception):
        updated.assert_writable(source / "clip.mp4")


def test_selected_source_root_cannot_overlap_output(tmp_path):
    from wedding_editor.core.policy import build_policy

    output = tmp_path / "output"
    output.mkdir()
    initial = build_policy(sources=(), output_root=output)
    with pytest.raises(Exception):
        initial.with_source_root(output)
