"""``logging`` uchun unit testlar."""

from __future__ import annotations

import logging

from wedding_editor.core.logging import get_logger, setup_logging


class TestSetup:
    def test_setup_is_idempotent(self) -> None:
        first = setup_logging("DEBUG", force=True)
        second = setup_logging("INFO")
        assert first is second
        assert first.level == logging.DEBUG

    def test_invalid_level_falls_back_to_info(self) -> None:
        logger = setup_logging("BUNDAY_LEVEL_YOQ", force=True)
        assert logger.level == logging.INFO

    def test_single_handler_after_repeated_setup(self) -> None:
        setup_logging(force=True)
        setup_logging(force=True)
        assert len(get_logger().handlers) == 1

    def test_noisy_libraries_are_quieted(self) -> None:
        setup_logging(force=True)
        assert logging.getLogger("PIL").level == logging.WARNING


class TestGetLogger:
    def test_root_logger_name(self) -> None:
        assert get_logger().name == "wedding_editor"

    def test_child_logger_is_namespaced(self) -> None:
        assert get_logger("sync").name == "wedding_editor.sync"
