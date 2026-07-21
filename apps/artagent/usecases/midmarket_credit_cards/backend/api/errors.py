"""Stable, correlation-aware HTTP failures for the mid-market cards API."""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from utils.ml_logging import get_logger

from ..domain.errors import (
    ConsentValidationError,
    DependencyUnavailableError,
    IdempotencyConflictError,
    ResourceNotFoundError,
)

logger = get_logger(__name__)
_CORRELATION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class ErrorModel(BaseModel):
    model_config = ConfigDict(alias_generator=_to_camel, populate_by_name=True)


class FieldError(ErrorModel):
    field: str
    message: str


class ErrorResponse(ErrorModel):
    code: str
    message: str
    correlation_id: str
    field_errors: list[FieldError] = Field(default_factory=list)


ERROR_RESPONSES = {
    401: {"model": ErrorResponse, "description": "Authentication required"},
    404: {"model": ErrorResponse, "description": "Resource unavailable"},
    409: {"model": ErrorResponse, "description": "Session state conflict"},
    422: {"model": ErrorResponse, "description": "Request validation failed"},
    503: {"model": ErrorResponse, "description": "Dependency unavailable"},
}


def correlation_id(request: Request) -> str:
    """Return a bounded caller correlation value or mint an opaque replacement."""
    candidate = request.headers.get("x-correlation-id", "").strip()
    if candidate and _CORRELATION_PATTERN.fullmatch(candidate):
        return candidate
    return str(uuid.uuid4())


def error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    field_errors: list[FieldError] | None = None,
) -> JSONResponse:
    request_id = correlation_id(request)
    body = ErrorResponse(
        code=code,
        message=message,
        correlation_id=request_id,
        field_errors=field_errors or [],
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json", by_alias=True),
        headers={"X-Correlation-ID": request_id},
    )


class MidmarketCardsApiRoute(APIRoute):
    """Confine safe error serialization to this vertical's routes."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original = super().get_route_handler()

        async def safe_handler(request: Request) -> Response:
            try:
                response = await original(request)
            except RequestValidationError as exc:
                errors = [
                    FieldError(
                        field=".".join(str(value) for value in error["loc"] if value != "body"),
                        message="Value is invalid",
                    )
                    for error in exc.errors()
                ]
                return error_response(
                    request,
                    status_code=422,
                    code="validation_failed",
                    message="Request validation failed",
                    field_errors=errors,
                )
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                return error_response(
                    request,
                    status_code=exc.status_code,
                    code=str(detail.get("code", "request_failed")),
                    message=str(detail.get("message", "Request could not be completed")),
                )
            except ResourceNotFoundError:
                return error_response(
                    request,
                    status_code=404,
                    code="resource_not_found",
                    message="Resource is unavailable",
                )
            except DependencyUnavailableError:
                return error_response(
                    request,
                    status_code=503,
                    code="dependency_unavailable",
                    message="A required service is temporarily unavailable",
                )
            except (ConsentValidationError, IdempotencyConflictError):
                return error_response(
                    request,
                    status_code=409,
                    code="session_state_conflict",
                    message="The request conflicts with current session state",
                )
            except Exception:
                logger.error("Unhandled mid-market cards API failure", extra={"error_code": "internal_error"})
                return error_response(
                    request,
                    status_code=500,
                    code="internal_error",
                    message="The request could not be completed",
                )
            response.headers["X-Correlation-ID"] = correlation_id(request)
            return response

        return safe_handler


__all__ = [
    "ERROR_RESPONSES",
    "ErrorResponse",
    "MidmarketCardsApiRoute",
    "correlation_id",
    "error_response",
]