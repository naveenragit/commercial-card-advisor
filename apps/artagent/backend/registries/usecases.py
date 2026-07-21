"""Explicit registration contracts for packaged vertical use cases."""

from __future__ import annotations

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter


class UseCaseRegistrationError(ValueError):
    """Raised when packaged use-case registration is invalid or ambiguous."""


@dataclass(frozen=True, slots=True)
class UseCaseRegistration:
    """Static surfaces contributed by one packaged vertical use case."""

    name: str
    display_name: str
    navigation_path: str
    is_exposed: Callable[[], bool]
    agent_roots: tuple[Path, ...]
    scenario_roots: tuple[Path, ...]
    tool_modules: tuple[str, ...]
    tool_names: tuple[str, ...]
    api_router: APIRouter
    api_prefix: str
    evaluation_root: Path


def validate_use_case_registrations(
    registrations: tuple[UseCaseRegistration, ...],
) -> tuple[UseCaseRegistration, ...]:
    """Validate packaged registration surfaces before application startup."""
    names: set[str] = set()
    api_prefixes: set[str] = set()
    tool_names: set[str] = set()

    for registration in registrations:
        if not registration.name or registration.name in names:
            raise UseCaseRegistrationError(
                f"Duplicate or empty use-case name: {registration.name!r}"
            )
        names.add(registration.name)

        if not registration.display_name.strip():
            raise UseCaseRegistrationError(
                f"Empty display name for use case: {registration.name}"
            )
        if (
            not registration.navigation_path.startswith("/")
            or registration.navigation_path.endswith("/")
        ):
            raise UseCaseRegistrationError(
                f"Invalid navigation path for {registration.name}: "
                f"{registration.navigation_path!r}"
            )

        if not registration.api_prefix.startswith("/") or registration.api_prefix.endswith("/"):
            raise UseCaseRegistrationError(
                f"Invalid API prefix for {registration.name}: {registration.api_prefix!r}"
            )
        if registration.api_prefix in api_prefixes:
            raise UseCaseRegistrationError(
                f"Duplicate use-case API prefix: {registration.api_prefix}"
            )
        api_prefixes.add(registration.api_prefix)

        roots = (*registration.agent_roots, *registration.scenario_roots)
        for root in (*roots, registration.evaluation_root):
            if not root.is_absolute() or not root.is_dir():
                raise UseCaseRegistrationError(
                    f"Invalid registration path for {registration.name}: {root}"
                )

        for module_name in registration.tool_modules:
            try:
                module_spec = importlib.util.find_spec(module_name) if module_name else None
            except (ImportError, ModuleNotFoundError, ValueError):
                module_spec = None
            if module_spec is None:
                raise UseCaseRegistrationError(
                    f"Invalid tool module for {registration.name}: {module_name!r}"
                )

        for tool_name in registration.tool_names:
            if not tool_name or tool_name in tool_names:
                raise UseCaseRegistrationError(
                    f"Duplicate or empty use-case tool name: {tool_name!r}"
                )
            tool_names.add(tool_name)

    return registrations


__all__ = [
    "UseCaseRegistration",
    "UseCaseRegistrationError",
    "validate_use_case_registrations",
]