from __future__ import annotations

import os
from pathlib import Path

import pytest

from wedding_editor.core import pinned_tools
from wedding_editor.core.errors import ToolIntegrityError


@pytest.mark.skipif(os.name == "nt", reason="The Win32 API is available on Windows.")
def test_pinned_tools_imports_without_loading_win32_on_non_windows() -> None:
    assert pinned_tools._kernel32 is None
    with pytest.raises(ToolIntegrityError, match="faqat Windows"):
        pinned_tools._open_exclusive(Path("unused.exe"))
