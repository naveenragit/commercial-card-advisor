from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.application.referrals import (
    ReferralContext,
    StoredReferral,
    create_referral,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.errors import (
    ConsentValidationError,
    IdempotencyConflictError,
    ResourceNotFoundError,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    ConsentEvent,
    ReferralRequest,
)
from tests.test_midmarket_ranking import _rank
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)

NOW = datetime(2026, 7, 11, 14, 0, tzinfo=timezone.utc)


class RecommendationStore:
    def __init__(self, recommendation) -> None:
        self.recommendation = recommendation
        self.calls: list[dict[str, str]] = []

    async def get_owned(self, **kwargs):
        self.calls.append(kwargs)
        return self.recommendation


class ConsentStore:
    def __init__(self, consent: ConsentEvent | None) -> None:
        self.consent = consent
        self.calls: list[dict] = []
        self.consumed = False

    async def consume(self, **kwargs):
        self.calls.append(kwargs)
        if self.consumed or self.consent is None:
            return None
        expected = {
            "consent_event_id": self.consent.consent_event_id,
            "tenant_id": self.consent.tenant_id,
            "subject_id": self.consent.subject_id,
            "session_id": self.consent.session_id,
            "account_id": self.consent.account_id,
            "recommendation_id": self.consent.recommendation_id,
            "product_ids": tuple(sorted(self.consent.product_ids)),
            "disclosure_versions": tuple(sorted(self.consent.disclosure_versions)),
        }
        if any(kwargs[name] != value for name, value in expected.items()):
            return None
        if kwargs["now"] >= self.consent.expires_at:
            return None
        self.consumed = True
        return self.consent


class ReferralStore:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str, str], StoredReferral] = {}
        self.find_calls: list[dict[str, str]] = []

    async def find_by_idempotency_key(self, **kwargs):
        self.find_calls.append(kwargs)
        return self.values.get(
            (kwargs["tenant_id"], kwargs["subject_id"], kwargs["idempotency_key"])
        )

    async def insert(
        self,
        *,
        record,
        idempotency_key: str,
        payload_fingerprint: str,
    ) -> None:
        key = (record.tenant_id, record.subject_id, idempotency_key)
        self.values[key] = StoredReferral(record, payload_fingerprint)


def _fixture():
    account = load_curated_dataset().accounts[0]
    recommendation = _rank(account)
    selected = recommendation.items[0].product_id
    context = ReferralContext(
        tenant_id=account.tenant_id,
        subject_id=account.subject_id,
        company_id=account.company_id,
        account_id=account.account_id,
        session_id=recommendation.session_id,
    )
    request = ReferralRequest(
        recommendation_id=recommendation.recommendation_id,
        selected_product_ids=[selected],
        customer_goals=["procurement", "controls"],
        consent_event_id="consent_referral_demo",
        disclosure_versions=["poc-disclosure-1.0.0"],
        preferred_follow_up_channel="secure_message",
    )
    consent = ConsentEvent(
        consent_event_id=request.consent_event_id,
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        account_id=context.account_id,
        recommendation_id=request.recommendation_id,
        product_ids=request.selected_product_ids,
        actor="customer",
        channel="ui",
        consent_text="I agree to a non-binding follow-up about this fictional product.",
        disclosure_versions=request.disclosure_versions,
        consented_at=NOW - timedelta(minutes=1),
        expires_at=NOW + timedelta(minutes=14),
    )
    return context, request, recommendation, consent


@pytest.mark.asyncio
async def test_referral_requires_exact_consent_binding_and_persists_evidence() -> None:
    context, request, recommendation, consent = _fixture()
    recommendations = RecommendationStore(recommendation)
    consents = ConsentStore(consent)
    referrals = ReferralStore()

    record = await create_referral(
        context=context,
        request=request,
        idempotency_key="idempotency_demo",
        recommendations=recommendations,
        consents=consents,
        referrals=referrals,
        now=NOW,
    )

    assert record.selected_product_ids == sorted(request.selected_product_ids)
    assert record.consent_text == consent.consent_text
    assert record.consented_at == consent.consented_at
    assert record.expires_at == NOW + timedelta(days=30)
    assert recommendations.calls == [
        {
            "tenant_id": context.tenant_id,
            "subject_id": context.subject_id,
            "session_id": context.session_id,
            "recommendation_id": request.recommendation_id,
        }
    ]
    assert consents.calls[0]["product_ids"] == tuple(sorted(request.selected_product_ids))
    assert consents.calls[0]["disclosure_versions"] == tuple(
        sorted(request.disclosure_versions)
    )


@pytest.mark.asyncio
async def test_same_idempotency_payload_returns_original_without_reconsuming() -> None:
    context, request, recommendation, consent = _fixture()
    recommendations = RecommendationStore(recommendation)
    consents = ConsentStore(consent)
    referrals = ReferralStore()
    first = await create_referral(
        context=context,
        request=request,
        idempotency_key="same_key",
        recommendations=recommendations,
        consents=consents,
        referrals=referrals,
        now=NOW,
    )
    second = await create_referral(
        context=context,
        request=request,
        idempotency_key="same_key",
        recommendations=recommendations,
        consents=consents,
        referrals=referrals,
        now=NOW + timedelta(seconds=1),
    )

    assert first == second
    assert len(consents.calls) == 1
    assert len(recommendations.calls) == 1


@pytest.mark.asyncio
async def test_same_key_changed_payload_conflicts_and_new_key_cannot_replay_consent() -> None:
    context, request, recommendation, consent = _fixture()
    recommendations = RecommendationStore(recommendation)
    consents = ConsentStore(consent)
    referrals = ReferralStore()
    await create_referral(
        context=context,
        request=request,
        idempotency_key="bound_key",
        recommendations=recommendations,
        consents=consents,
        referrals=referrals,
        now=NOW,
    )
    changed = request.model_copy(update={"preferred_follow_up_channel": "relationship_manager"})

    with pytest.raises(IdempotencyConflictError, match="different payload"):
        await create_referral(
            context=context,
            request=changed,
            idempotency_key="bound_key",
            recommendations=recommendations,
            consents=consents,
            referrals=referrals,
            now=NOW,
        )
    with pytest.raises(ConsentValidationError, match="missing, expired, used, or mismatched"):
        await create_referral(
            context=context,
            request=request,
            idempotency_key="different_key",
            recommendations=recommendations,
            consents=consents,
            referrals=referrals,
            now=NOW,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("mismatch", ["owner", "session", "product", "disclosure"])
async def test_mismatched_consent_or_recommendation_is_rejected(mismatch: str) -> None:
    context, request, recommendation, consent = _fixture()
    if mismatch == "owner":
        recommendation = None
    elif mismatch == "session":
        consent = consent.model_copy(update={"session_id": "session_other"})
    elif mismatch == "product":
        request = request.model_copy(update={"selected_product_ids": ["cedar_cashback"]})
    else:
        request = request.model_copy(update={"disclosure_versions": ["other-disclosure"]})

    error = ResourceNotFoundError if mismatch == "owner" else ConsentValidationError
    with pytest.raises(error):
        await create_referral(
            context=context,
            request=request,
            idempotency_key=f"key_{mismatch}",
            recommendations=RecommendationStore(recommendation),
            consents=ConsentStore(consent),
            referrals=ReferralStore(),
            now=NOW,
        )