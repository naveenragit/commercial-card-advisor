"""Stable domain failures for the mid-market commercial-card use case."""


class MidmarketCardsError(RuntimeError):
    """Base error carrying a stable public code and safe message."""

    code = "internal_error"


class ResourceNotFoundError(MidmarketCardsError):
    code = "resource_not_found"


class DependencyUnavailableError(MidmarketCardsError):
    code = "dependency_unavailable"
    propagate_from_tool_registry = True


class ConsentValidationError(MidmarketCardsError):
    code = "consent_invalid"


class IdempotencyConflictError(MidmarketCardsError):
    code = "idempotency_conflict"


__all__ = [
    "ConsentValidationError",
    "DependencyUnavailableError",
    "IdempotencyConflictError",
    "MidmarketCardsError",
    "ResourceNotFoundError",
]