"""``python -m wedding_editor`` va PyInstaller ``.exe`` uchun kirish nuqtasi."""

from __future__ import annotations

import sys

from wedding_editor.cli import main

if __name__ == "__main__":
    if getattr(sys, "frozen", False) and len(sys.argv) <= 1:
        sys.argv.append("gui")
    main()
