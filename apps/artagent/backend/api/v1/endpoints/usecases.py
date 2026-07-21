"""Navigation discovery for explicitly registered vertical use cases."""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from apps.artagent.backend.registries.usecase_index import get_use_case_registrations

router = APIRouter()


class UseCaseInfo(BaseModel):
    """One currently exposed navigation destination."""

    name: str
    display_name: str
    navigation_path: str


class UseCaseListResponse(BaseModel):
    """Currently exposed packaged use cases."""

    use_cases: list[UseCaseInfo]


@router.get("/usecases", response_model=UseCaseListResponse, tags=["Use Cases"])
async def list_exposed_use_cases() -> UseCaseListResponse:
    """List navigation destinations whose refreshable exposure flags are enabled."""
    return UseCaseListResponse(
        use_cases=[
            UseCaseInfo(
                name=registration.name,
                display_name=registration.display_name,
                navigation_path=registration.navigation_path,
            )
            for registration in get_use_case_registrations()
            if registration.is_exposed()
        ]
    )