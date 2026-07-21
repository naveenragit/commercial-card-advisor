from __future__ import annotations

from datetime import datetime, timezone

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.application.recommendations import (
    RecommendationContext,
    create_recommendations,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from tests.test_midmarket_ranking import _candidates, _needs


class AccountReader:
    def __init__(self, account) -> None:
        self.account = account
        self.calls: list[dict[str, str]] = []

    async def get_owned_account(self, **kwargs):
        self.calls.append(kwargs)
        return self.account


class ProductSearcher:
    def __init__(self, candidates) -> None:
        self.candidates = candidates
        self.calls: list[dict] = []

    async def search(self, needs, *, as_of):
        self.calls.append({"needs": needs, "as_of": as_of})
        return self.candidates


class RecommendationWriter:
    def __init__(self) -> None:
        self.saved = []

    async def save(self, recommendation) -> None:
        self.saved.append(recommendation)


@pytest.mark.asyncio
@pytest.mark.parametrize("with_candidates", [True, False])
async def test_recommendation_service_is_owner_bound_and_degrades_without_results(
    with_candidates: bool,
) -> None:
    account = load_curated_dataset().accounts[0]
    context = RecommendationContext(
        tenant_id="real_tenant",
        subject_id="real_subject",
        session_id="session_demo",
        account_id=account.account_id,
        account_source_tenant_id=account.tenant_id,
        account_source_subject_id=account.subject_id,
    )
    accounts = AccountReader(account)
    products = ProductSearcher(_candidates() if with_candidates else [])
    recommendations = RecommendationWriter()
    now = datetime(2026, 7, 11, tzinfo=timezone.utc)

    result = await create_recommendations(
        context=context,
        recommendation_id="recommendation_demo",
        needs=_needs(),
        accounts=accounts,
        products=products,
        recommendations=recommendations,
        created_at=now,
    )

    assert accounts.calls == [
        {
            "tenant_id": context.account_source_tenant_id,
            "subject_id": context.account_source_subject_id,
            "account_id": context.account_id,
        }
    ]
    assert recommendations.saved == [result]
    assert result.tenant_id == context.tenant_id
    assert result.subject_id == context.subject_id
    if with_candidates:
        assert result.status == "partial"
        assert len(result.items) == 3
    else:
        assert result.status == "insufficient_information"
        assert result.items == []