from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    ConsentEvent,
    SessionFeeCredit,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.session_resources import (
    RedisConsentStore,
    RedisFeeCreditStore,
    RedisRecommendationStore,
)

from tests.test_midmarket_ranking import _rank


class FakeRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.read_keys: list[str] = []

    async def get_value_async(self, key: str) -> str | None:
        self.read_keys.append(key)
        return self.values.get(key)

    async def set_value_async(
        self,
        key: str,
        value: str,
        ttl_seconds: int | None = None,
    ) -> bool:
        assert ttl_seconds == 3600
        self.values[key] = value
        return True

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        assert 0 < ttl_seconds <= 3600
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete_value_if_equals_async(self, key: str, expected_value: str) -> bool:
        if self.values.get(key) != expected_value:
            return False
        del self.values[key]
        return True


@pytest.mark.asyncio
async def test_recommendation_store_qualifies_reads_by_complete_owner_tuple() -> None:
    redis = FakeRedis()
    store = RedisRecommendationStore(redis)
    recommendation = _rank(load_curated_dataset().accounts[0])
    await store.save(recommendation)

    assert (
        await store.get_owned(
            tenant_id=recommendation.tenant_id,
            subject_id=recommendation.subject_id,
            session_id=recommendation.session_id,
            recommendation_id=recommendation.recommendation_id,
        )
        == recommendation
    )
    assert (
        await store.get_owned(
            tenant_id=recommendation.tenant_id,
            subject_id="subject_other",
            session_id=recommendation.session_id,
            recommendation_id=recommendation.recommendation_id,
        )
        is None
    )
    assert len(set(redis.read_keys)) == 2


@pytest.mark.asyncio
async def test_fee_credit_store_is_owner_bound_idempotent_and_clearable() -> None:
    redis = FakeRedis()
    store = RedisFeeCreditStore(redis)
    account = load_curated_dataset().accounts[2]
    fee = account.fee_assessments[0]
    credit = SessionFeeCredit(
        tenant_id="tenant_demo",
        subject_id="subject_demo",
        session_id="session_demo",
        account_id=account.account_id,
        fee_id=fee.fee_id,
        fee_type=fee.fee_type,
        amount=fee.amount,
        credited_at=datetime(2026, 7, 15, 12, 0, tzinfo=UTC),
    )

    assert await store.create(credit) == credit
    assert await store.create(credit) == credit
    assert (
        await store.get_owned(
            tenant_id=credit.tenant_id,
            subject_id=credit.subject_id,
            session_id=credit.session_id,
            account_id=credit.account_id,
        )
        == credit
    )
    assert (
        await store.get_owned(
            tenant_id=credit.tenant_id,
            subject_id="subject_other",
            session_id=credit.session_id,
            account_id=credit.account_id,
        )
        is None
    )

    await store.clear(
        tenant_id=credit.tenant_id,
        subject_id=credit.subject_id,
        session_id=credit.session_id,
        account_id=credit.account_id,
    )

    assert (
        await store.get_owned(
            tenant_id=credit.tenant_id,
            subject_id=credit.subject_id,
            session_id=credit.session_id,
            account_id=credit.account_id,
        )
        is None
    )


@pytest.mark.asyncio
async def test_consent_store_consumes_exact_binding_once() -> None:
    redis = FakeRedis()
    store = RedisConsentStore(redis)
    now = datetime(2026, 7, 11, 15, 0, tzinfo=UTC)
    consent = ConsentEvent(
        consent_event_id="consent_demo_event",
        tenant_id="tenant_demo",
        subject_id="subject_demo",
        session_id="session_demo",
        account_id="account_demo",
        recommendation_id="recommendation_demo",
        product_ids=["product_demo"],
        actor="customer",
        channel="ui",
        consent_text="I agree to a non-binding fictional product follow-up.",
        disclosure_versions=["poc-disclosure-1.0.0"],
        consented_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    await store.create(consent, now=now)

    mismatched = await store.consume(
        consent_event_id=consent.consent_event_id,
        tenant_id=consent.tenant_id,
        subject_id=consent.subject_id,
        session_id=consent.session_id,
        account_id=consent.account_id,
        recommendation_id=consent.recommendation_id,
        product_ids=("product_other",),
        disclosure_versions=tuple(consent.disclosure_versions),
        now=now,
    )
    assert mismatched is None

    consumed = await store.consume(
        consent_event_id=consent.consent_event_id,
        tenant_id=consent.tenant_id,
        subject_id=consent.subject_id,
        session_id=consent.session_id,
        account_id=consent.account_id,
        recommendation_id=consent.recommendation_id,
        product_ids=tuple(consent.product_ids),
        disclosure_versions=tuple(consent.disclosure_versions),
        now=now,
    )
    assert consumed is not None and consumed.used_at == now
    assert (
        await store.consume(
            consent_event_id=consent.consent_event_id,
            tenant_id=consent.tenant_id,
            subject_id=consent.subject_id,
            session_id=consent.session_id,
            account_id=consent.account_id,
            recommendation_id=consent.recommendation_id,
            product_ids=tuple(consent.product_ids),
            disclosure_versions=tuple(consent.disclosure_versions),
            now=now,
        )
        is None
    )
