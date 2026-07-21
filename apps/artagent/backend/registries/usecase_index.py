"""Validated index of vertical use cases packaged with the backend."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from apps.artagent.backend.registries.usecases import (
    UseCaseRegistration,
    validate_use_case_registrations,
)
from apps.artagent.usecases.midmarket_credit_cards.registration import (
    REGISTRATION as MIDMARKET_CREDIT_CARDS,
)

USE_CASE_REGISTRATIONS = validate_use_case_registrations((MIDMARKET_CREDIT_CARDS,))


def get_use_case_registrations() -> tuple[UseCaseRegistration, ...]:
    """Return the immutable, startup-validated packaged registrations."""
    return USE_CASE_REGISTRATIONS


def get_registered_agent_roots() -> tuple[Path, ...]:
    """Return explicit YAML agent roots contributed by packaged use cases."""
    return tuple(
        root
        for registration in USE_CASE_REGISTRATIONS
        for root in registration.agent_roots
    )


def get_registered_scenario_roots() -> tuple[Path, ...]:
    """Return explicit scenario roots contributed by packaged use cases."""
    return tuple(
        root
        for registration in USE_CASE_REGISTRATIONS
        for root in registration.scenario_roots
    )


def include_registered_use_case_routes(router: APIRouter) -> None:
    """Mount every packaged vertical router on the shared API router."""
    for registration in USE_CASE_REGISTRATIONS:
        router.include_router(registration.api_router, prefix=registration.api_prefix)


__all__ = [
    "USE_CASE_REGISTRATIONS",
    "get_registered_agent_roots",
    "get_registered_scenario_roots",
    "get_use_case_registrations",
    "include_registered_use_case_routes",
]