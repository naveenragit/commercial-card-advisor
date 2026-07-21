"""HTTP contracts for the mid-market commercial cards use case."""

from fastapi import APIRouter

from .resources import router as resources_router
from .sessions import router as sessions_router

router = APIRouter()
router.include_router(sessions_router)
router.include_router(resources_router)

__all__ = ["router"]