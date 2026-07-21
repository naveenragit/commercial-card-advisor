"""Consent-bound, idempotent non-binding referral creation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from ..domain.errors import (
    ConsentValidationError,
    IdempotencyConflictError,
    ResourceNotFoundError,
)
from ..domain.models import (
    ConsentEvent,
    RecommendationSet,
    ReferralRecord,
    ReferralRequest,
)
from ..observability import observe_operation


@dataclass(frozen=True, slots=True)
class ReferralContext:
    """Trusted owner/session binding injected outside model-controlled arguments."""

    tenant_id: str
    subject_id: str
    company_id: str
    account_id: str
    session_id: str


@dataclass(frozen=True, slots=True)
class StoredReferral:
    record: ReferralRecord
    payload_fingerprint: str


class RecommendationStore(Protocol):
    async def get_owned(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        recommendation_id: str,
    ) -> RecommendationSet | None: ...


class ConsentStore(Protocol):
    async def consume(
        self,
        *,
        consent_event_id: str,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
        recommendation_id: str,
        product_ids: tuple[str, ...],
        disclosure_versions: tuple[str, ...],
        now: datetime,
    ) -> ConsentEvent | None: ...


class ReferralStore(Protocol):
    async def find_by_idempotency_key(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        idempotency_key: str,
    ) -> StoredReferral | None: ...

    async def insert(
        self,
        *,
        record: ReferralRecord,
        idempotency_key: str,
        payload_fingerprint: str,
    ) -> None: ...


def _payload_fingerprint(context: ReferralContext, request: ReferralRequest) -> str:
    payload = {
        "tenantId": context.tenant_id,
        "subjectId": context.subject_id,
        "companyId": context.company_id,
        "accountId": context.account_id,
        "sessionId": context.session_id,
        "request": request.model_dump(mode="json", by_alias=True),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _referral_id(context: ReferralContext, idempotency_key: str) -> str:
    digest = hashlib.sha256(
        f"{context.tenant_id}\n{context.subject_id}\n{idempotency_key}".encode("utf-8")
    ).hexdigest()
    return f"referral_{digest[:24]}"


async def _create_referral(
    *,
    context: ReferralContext,
    request: ReferralRequest,
    idempotency_key: str,
    recommendations: RecommendationStore,
    consents: ConsentStore,
    referrals: ReferralStore,
    now: datetime,
    retention_days: int = 30,
) -> tuple[ReferralRecord, bool]:
    if not idempotency_key.strip() or len(idempotency_key) > 160:
        raise IdempotencyConflictError("A valid idempotency key is required")
    fingerprint = _payload_fingerprint(context, request)
    existing = await referrals.find_by_idempotency_key(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        idempotency_key=idempotency_key,
    )
    if existing is not None:
        if existing.payload_fingerprint != fingerprint:
            raise IdempotencyConflictError("Idempotency key was used with a different payload")
        return existing.record, True

    recommendation = await recommendations.get_owned(
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        recommendation_id=request.recommendation_id,
    )
    if recommendation is None:
        raise ResourceNotFoundError("Recommendation was not found")
    if recommendation.account_id != context.account_id:
        raise ResourceNotFoundError("Recommendation was not found")
    recommended_products = {item.product_id for item in recommendation.items}
    selected_products = set(request.selected_product_ids)
    if not selected_products <= recommended_products:
        raise ConsentValidationError("Selected products are not bound to the recommendation")

    consent = await consents.consume(
        consent_event_id=request.consent_event_id,
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        session_id=context.session_id,
        account_id=context.account_id,
        recommendation_id=request.recommendation_id,
        product_ids=tuple(sorted(request.selected_product_ids)),
        disclosure_versions=tuple(sorted(request.disclosure_versions)),
        now=now,
    )
    if consent is None:
        raise ConsentValidationError("Consent is missing, expired, used, or mismatched")

    record = ReferralRecord(
        referral_id=_referral_id(context, idempotency_key),
        tenant_id=context.tenant_id,
        subject_id=context.subject_id,
        company_id=context.company_id,
        account_id=context.account_id,
        session_id=context.session_id,
        recommendation_id=request.recommendation_id,
        selected_product_ids=sorted(request.selected_product_ids),
        customer_goals=request.customer_goals,
        consent_event_id=consent.consent_event_id,
        consent_channel=consent.channel,
        consent_text=consent.consent_text,
        consented_at=consent.consented_at,
        disclosure_versions=sorted(request.disclosure_versions),
        preferred_follow_up_channel=request.preferred_follow_up_channel,
        status="requested",
        created_at=now,
        updated_at=now,
        expires_at=now + timedelta(days=retention_days),
    )
    await referrals.insert(
        record=record,
        idempotency_key=idempotency_key,
        payload_fingerprint=fingerprint,
    )
    return record, False


async def create_referral(
    *,
    context: ReferralContext,
    request: ReferralRequest,
    idempotency_key: str,
    recommendations: RecommendationStore,
    consents: ConsentStore,
    referrals: ReferralStore,
    now: datetime,
    retention_days: int = 30,
) -> ReferralRecord:
    """Create one non-binding referral only from exact, unexpired, one-use consent."""
    with observe_operation(
        "referral",
        attributes={"session.id": context.session_id},
    ) as operation:
        record, repeated = await _create_referral(
            context=context,
            request=request,
            idempotency_key=idempotency_key,
            recommendations=recommendations,
            consents=consents,
            referrals=referrals,
            now=now,
            retention_days=retention_days,
        )
        operation.set_result(
            code="idempotent_repeat" if repeated else "referral_created",
            result_count=1,
        )
        return record


__all__ = [
    "ConsentStore",
    "RecommendationStore",
    "ReferralContext",
    "ReferralStore",
    "StoredReferral",
    "create_referral",
]