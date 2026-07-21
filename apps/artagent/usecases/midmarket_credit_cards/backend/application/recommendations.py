"""Owner-bound recommendation orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from ..domain.models import (
    CommercialCardAccountProfile,
    CommercialCardNeeds,
    ProductSearchCandidate,
    RecommendationSet,
    to_ranking_signals,
)
from ..domain.ranking import rank_products
from ..observability import observe_operation


@dataclass(frozen=True, slots=True)
class RecommendationContext:
    tenant_id: str
    subject_id: str
    session_id: str
    account_id: str
    account_source_tenant_id: str
    account_source_subject_id: str


class AccountReader(Protocol):
    async def get_owned_account(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        account_id: str,
    ) -> CommercialCardAccountProfile: ...


class ProductSearcher(Protocol):
    async def search(
        self,
        needs: CommercialCardNeeds,
        *,
        as_of: date,
    ) -> list[ProductSearchCandidate]: ...


class RecommendationWriter(Protocol):
    async def save(self, recommendation: RecommendationSet) -> None: ...


async def create_recommendations(
    *,
    context: RecommendationContext,
    recommendation_id: str,
    needs: CommercialCardNeeds,
    accounts: AccountReader,
    products: ProductSearcher,
    recommendations: RecommendationWriter,
    created_at: datetime,
) -> RecommendationSet:
    """Read, retrieve, rank, and store one reproducible owner-bound result."""
    with observe_operation(
        "recommendation",
        attributes={"session.id": context.session_id},
    ) as recommendation_operation:
        account = await accounts.get_owned_account(
            tenant_id=context.account_source_tenant_id,
            subject_id=context.account_source_subject_id,
            account_id=context.account_id,
        )
        candidates = await products.search(needs, as_of=created_at.date())
        with observe_operation("ranking") as ranking_operation:
            result = rank_products(
                recommendation_id=recommendation_id,
                tenant_id=context.tenant_id,
                subject_id=context.subject_id,
                session_id=context.session_id,
                account_id=context.account_id,
                needs=needs,
                signals=to_ranking_signals(account),
                candidates=candidates,
                created_at=created_at,
            )
            confidence = (
                result.items[0].confidence
                if result.items
                else "insufficient_information"
            )
            ranking_operation.set_result(
                code=result.status,
                result_count=len(result.items),
                confidence=confidence,
            )
        await recommendations.save(result)
        recommendation_operation.set_result(
            code=result.status,
            result_count=len(result.items),
            confidence=confidence,
        )
        return result


__all__ = ["RecommendationContext", "create_recommendations"]