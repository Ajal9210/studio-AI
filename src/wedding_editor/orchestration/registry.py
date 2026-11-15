"""Deterministic module registration and dependency ordering."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .contracts import ModuleSpec, StageResult


class ModuleRegistryError(ValueError):
    """Raised for duplicate, missing or cyclic module registrations."""


ModuleExecutor = Callable[[Any], StageResult]


@dataclass(frozen=True, slots=True)
class RegisteredModule:
    spec: ModuleSpec
    executor: ModuleExecutor


class ModuleRegistry:
    """In-memory registry; registration never executes module code."""

    def __init__(self) -> None:
        self._modules: dict[str, RegisteredModule] = {}

    @property
    def module_ids(self) -> tuple[str, ...]:
        """Registered IDs in insertion order."""
        return tuple(self._modules)

    def register(self, spec: ModuleSpec, executor: ModuleExecutor) -> None:
        """Register one module. Existing IDs cannot be silently replaced."""
        if spec.module_id in self._modules:
            raise ModuleRegistryError(f"Module already registered: {spec.module_id}")
        self._modules[spec.module_id] = RegisteredModule(spec=spec, executor=executor)

    def get(self, module_id: str) -> RegisteredModule:
        """Return a registered module or raise a useful error."""
        try:
            return self._modules[module_id]
        except KeyError as exc:
            raise ModuleRegistryError(f"Module is not registered: {module_id}") from exc

    def resolve_order(self, requested_module_ids: Iterable[str]) -> tuple[ModuleSpec, ...]:
        """Resolve dependencies with deterministic depth-first topological ordering."""
        ordered: list[str] = []
        visiting: list[str] = []
        visited: set[str] = set()

        def visit(module_id: str) -> None:
            if module_id in visited:
                return
            if module_id in visiting:
                cycle_start = visiting.index(module_id)
                cycle = " -> ".join((*visiting[cycle_start:], module_id))
                raise ModuleRegistryError(f"Module dependency cycle: {cycle}")

            registered = self.get(module_id)
            visiting.append(module_id)
            for dependency in registered.spec.dependencies:
                visit(dependency)
            visiting.pop()
            visited.add(module_id)
            ordered.append(module_id)

        for module_id in requested_module_ids:
            visit(module_id)

        return tuple(self._modules[module_id].spec for module_id in ordered)
