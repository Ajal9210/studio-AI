"""Logging sozlamalari.

Phase 0 da faqat konsol logging ishlatiladi. Faylga yozish (``logs/run.log``)
Phase 1 da qo'shiladi — u ham :class:`~wedding_editor.core.safe_io.SafeWriter`
orqali, ya'ni output ildizidan tashqariga yozilmaydi.
"""

from __future__ import annotations

import logging
from typing import Final

from rich.logging import RichHandler

__all__ = ["get_logger", "setup_logging"]

_FORMAT: Final = "%(message)s"
_DEFAULT_LEVEL: Final = logging.INFO
_configured = False


def setup_logging(level: str | int = "INFO", *, force: bool = False) -> logging.Logger:
    """Root loggerni Rich bilan sozlaydi (idempotent)."""
    global _configured
    logger = logging.getLogger("wedding_editor")
    if _configured and not force:
        return logger

    if isinstance(level, str):
        level = logging.getLevelName(level.upper())
        if not isinstance(level, int):
            level = _DEFAULT_LEVEL

    handler = RichHandler(
        rich_tracebacks=True,
        tracebacks_suppress=[],
        show_path=False,
        markup=False,
    )
    handler.setFormatter(logging.Formatter(_FORMAT, datefmt="[%X]"))

    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False

    # Uchinchi tomon kutubxonalarining shovqinini kamaytiramiz.
    for noisy in ("PIL", "matplotlib", "numba", "librosa"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Modul loggerni qaytaradi (``wedding_editor.<name>``)."""
    if name:
        return logging.getLogger(f"wedding_editor.{name}")
    return logging.getLogger("wedding_editor")
