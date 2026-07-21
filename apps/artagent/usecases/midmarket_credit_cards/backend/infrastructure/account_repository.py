"""Owner-scoped MongoDB account access."""

from __future__ import annotations

from typing import Any, Protocol

from pymongo.errors import PyMongoError

from ..domain.errors import DependencyUnavailableError, ResourceNotFoundError
from ..domain.models import CommercialCardAccountProfile
from ..observability import observe_operation


class AccountCollection(Protocol):
    async def find_one(self, filter: dict[str, object]) -> dict[str, Any] | None: ...


class AccountRepository:
    """Read synthetic accounts only through their complete owner tuple."""

    def __init__(self, collection: AccountCollection) -> None:
        self._collection = collection

    async def get_owned_account(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        account_id: str,
    ) -> CommercialCardAccountProfile:
        owner_filter = {
            "tenantId": tenant_id,
            "subjectId": subject_id,
            "accountId": account_id,
        }
        with observe_operation("account") as operation:
            try:
                document = await self._collection.find_one(owner_filter)
            except PyMongoError as exc:
                operation.fail(code="dependency_unavailable")
                raise DependencyUnavailableError("Account data is temporarily unavailable") from exc
            if document is None:
                operation.fail(code="resource_not_found")
                raise ResourceNotFoundError("Account was not found")
            payload = {
                key: value
                for key, value in document.items()
                if key not in {"_id", "datasetVersion"}
            }
            operation.set_result(code="account_loaded", result_count=1)
            return CommercialCardAccountProfile.model_validate(payload)


__all__ = ["AccountRepository"]