"""Synthetic tests for deterministic AI Core module dependency ordering."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from wedding_editor.orchestration.contracts import ModuleSpec, StageResult, StageStatus
from wedding_editor.orchestration.registry import ModuleRegistry, ModuleRegistryError


def _executor(module_id: str) -> Callable[[Any], StageResult]:
    def execute(_context: Any) -> StageResult:
        return StageResult(
            module_id=module_id,
            status=StageStatus.COMPLETED,
            implementation_version="test",
        )

    return execute


def _spec(module_id: str, *dependencies: str) -> ModuleSpec:
    return ModuleSpec(
        module_id=module_id,
        implementation_version="test",
        dependencies=dependencies,
    )


def test_registry_resolves_dependencies_before_requested_module() -> None:
    registry = ModuleRegistry()
    registry.register(_spec("media_inventory"), _executor("media_inventory"))
    registry.register(_spec("scene_detection", "media_inventory"), _executor("scene_detection"))
    registry.register(
        _spec("timeline_assembly", "scene_detection", "media_inventory"),
        _executor("timeline_assembly"),
    )

    ordered = registry.resolve_order(("timeline_assembly",))

    assert [module.module_id for module in ordered] == [
        "media_inventory",
        "scene_detection",
        "timeline_assembly",
    ]


def test_registry_deduplicates_shared_dependencies() -> None:
    registry = ModuleRegistry()
    registry.register(_spec("ingest"), _executor("ingest"))
    registry.register(_spec("scenes", "ingest"), _executor("scenes"))
    registry.register(_spec("sync", "ingest"), _executor("sync"))

    ordered = registry.resolve_order(("scenes", "sync"))

    assert [module.module_id for module in ordered] == ["ingest", "scenes", "sync"]


def test_registry_rejects_missing_requested_module() -> None:
    registry = ModuleRegistry()

    with pytest.raises(ModuleRegistryError, match="not registered"):
        registry.resolve_order(("missing_module",))


def test_registry_rejects_missing_dependency() -> None:
    registry = ModuleRegistry()
    registry.register(_spec("timeline", "missing_scene_index"), _executor("timeline"))

    with pytest.raises(ModuleRegistryError, match="missing_scene_index"):
        registry.resolve_order(("timeline",))


def test_registry_rejects_dependency_cycle() -> None:
    registry = ModuleRegistry()
    registry.register(_spec("module_a", "module_b"), _executor("module_a"))
    registry.register(_spec("module_b", "module_a"), _executor("module_b"))

    with pytest.raises(ModuleRegistryError, match="dependency cycle"):
        registry.resolve_order(("module_a",))


def test_registry_does_not_replace_existing_registration() -> None:
    registry = ModuleRegistry()
    registry.register(_spec("media_inventory"), _executor("media_inventory"))

    with pytest.raises(ModuleRegistryError, match="already registered"):
        registry.register(_spec("media_inventory"), _executor("media_inventory"))
