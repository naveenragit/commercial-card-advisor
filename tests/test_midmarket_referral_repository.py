from __future__ import annotations

from copy import deepcopy

import pytest
from bson import BSON

from apps.artagent.usecases.midmarket_credit_cards.backend.application.referrals import (
    ReferralContext,
    create_referral,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.referral_repository import (
    ReferralRepository,
)
from tests.test_midmarket_referrals import (
    NOW,
    ConsentStore,
    RecommendationStore,
    _fixture,
)


class MemoryCollection:
    def __init__(self) -> None:
        self.documents: list[dict] = []
        self.filters: list[dict[str, object]] = []

    async def find_one(self, filter: dict[str, object]):
        self.filters.append(deepcopy(filter))
        return next(
            (
                deepcopy(document)
                for document in self.documents
                if all(document.get(key) == value for key, value in filter.items())
            ),
            None,
        )

    async def insert_one(self, document: dict[str, object]):
        BSON.encode(document)
        self.documents.append(deepcopy(document))
        return object()


@pytest.mark.asyncio
async def test_referral_repository_uses_owner_key_and_bson_utc_dates() -> None:
    context, request, recommendation, consent = _fixture()
    collection = MemoryCollection()
    repository = ReferralRepository(collection)

    created = await create_referral(
        context=context,
        request=request,
        idempotency_key="durable_key",
        recommendations=RecommendationStore(recommendation),
        consents=ConsentStore(consent),
        referrals=repository,
        now=NOW,
    )
    stored = await repository.find_by_idempotency_key(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        idempotency_key="durable_key",
    )

    assert stored is not None and stored.record == created
    assert collection.filters == [
        {
            "tenantId": context.tenant_id,
            "subjectId": context.subject_id,
            "idempotencyKey": "durable_key",
        },
        {
            "tenantId": context.tenant_id,
            "subjectId": context.subject_id,
            "idempotencyKey": "durable_key",
        },
    ]
    assert collection.documents[0]["expiresAt"].tzinfo is not None