"""Owner-bound REST resources for the mid-market commercial-card experience."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import Field, field_validator

from ..application.fee_credits import FeeCreditContext, get_effective_account
from ..application.referrals import ReferralContext, create_referral
from ..domain.errors import ConsentValidationError, ResourceNotFoundError
from ..domain.models import (
    CommercialCardAccountProfile,
    CommercialCardFeeAssessment,
    CommercialCardProduct,
    CommercialCardTransaction,
    ConsentEvent,
    CurrentCardSnapshot,
    Goal,
    Money,
    NeedProfile,
    ProjectionContract,
    RecommendationItem,
    RecommendationSet,
    ReferralRecord,
    ReferralRequest,
    SpendCategory,
    SyntheticCustomer,
)
from ..infrastructure.demo_catalog import DemoCompanyCatalog
from ..projection import ProjectionCursorError
from ..resources import MidmarketCardsDataResources
from ..session_security import (
    Principal,
    SessionAuthority,
    SessionAuthorizationError,
    SessionBinding,
)
from .errors import ERROR_RESPONSES, MidmarketCardsApiRoute
from .sessions import (
    ApiModel,
    AuthorityDependency,
    DemoCatalogDependency,
    PrincipalDependency,
    ProjectionStoreDependency,
)

router = APIRouter(route_class=MidmarketCardsApiRoute, responses=ERROR_RESPONSES)
_DISCLOSURE_VERSION = "poc-disclosure-1.0.0"
_CONSENT_TEXT = "I agree to a non-binding follow-up about the selected demo products."


class DemoCompanyResponse(ApiModel):
    account_id: str
    company_id: str
    company_name: str
    customer_name: str
    customer_role: str
    synthetic: Literal[True] = True


class SessionProjectionResponse(ApiModel):
    session_id: str
    account_id: str
    scenario: str
    orchestration_mode: str
    expires_at: int
    cursor: str | None
    gap: bool
    events: list[ProjectionContract]


class AccountSummaryResponse(ApiModel):
    account_id: str
    company_id: str
    company_name: str
    synthetic: Literal[True] = True
    industry: str
    headquarters_region: str
    annual_revenue_band: str
    employee_count_band: str
    relationship_status: str
    account_status: str
    delinquency_status: str
    aggregate_credit_limit: Money
    aggregate_current_balance: Money
    aggregate_available_credit: Money
    cardholder_count: int
    active_card_count: int
    current_products: list[str]
    customer: SyntheticCustomer
    current_cards: list[CurrentCardSnapshot]
    recent_transactions: list[CommercialCardTransaction]
    fee_assessments: list[CommercialCardFeeAssessment]
    trailing_twelve_month_spend: Money
    spend_by_category: dict[SpendCategory, Decimal]
    need_profile: NeedProfile
    requested_capabilities: list[str]
    current_capability_gaps: list[str]
    current_pain_points: list[str]
    review_date: date
    as_of: datetime

    @classmethod
    def from_profile(cls, account: CommercialCardAccountProfile) -> AccountSummaryResponse:
        return cls.model_validate(
            account.model_dump(
                exclude={
                    "schema_version",
                    "tenant_id",
                    "subject_id",
                    "years_in_business_band",
                    "requested_cardholder_band",
                    "service_notes",
                    "source_version",
                }
            )
        )


class ProductDetailResponse(ApiModel):
    product_id: str
    name: str
    fictional: Literal[True]
    category: str
    card_tier: str
    payment_type: str
    segment: Literal["midmarket"]
    summary: str
    ideal_for: list[str]
    features: list[str]
    spend_categories: list[SpendCategory]
    controls: list[str]
    integrations: list[str]
    reward_type: str
    reward_unit: str
    base_reward_rate: Decimal
    reward_details: list[str]
    welcome_offer_summary: str
    welcome_bonus_points: int
    welcome_bonus_value_amount: Decimal
    welcome_bonus_spend_amount: Decimal
    welcome_bonus_spend_months: int
    annual_fee_amount: Decimal
    additional_card_fee_amount: Decimal
    foreign_transaction_fee_percent: Decimal
    balance_transfer_fee_percent: Decimal
    cash_advance_fee_percent: Decimal
    late_payment_fee_amount: Decimal
    returned_payment_fee_amount: Decimal
    minimum_interest_charge_amount: Decimal
    purchase_apr_min_percent: Decimal | None
    purchase_apr_max_percent: Decimal | None
    intro_purchase_apr_percent: Decimal | None
    intro_purchase_apr_months: int
    balance_transfer_apr_percent: Decimal | None
    intro_balance_transfer_apr_percent: Decimal | None
    intro_balance_transfer_months: int
    cash_advance_apr_percent: Decimal | None
    penalty_apr_percent: Decimal | None
    grace_period_days: int
    fee_details: list[str]
    travel_benefits: list[str]
    protection_benefits: list[str]
    credit_limit_terms: str
    fee_schedule_complete: Literal[True]
    interest_terms_complete: Literal[True]
    eligible_revenue_bands: list[str]
    terms_summary: str
    tradeoffs: list[str]
    disclosures: list[str]
    active: bool
    effective_from: datetime
    effective_to: datetime | None
    catalog_version: str
    terms_version: str

    @classmethod
    def from_product(cls, product: CommercialCardProduct) -> ProductDetailResponse:
        return cls.model_validate(
            product.model_dump(exclude={"source_urn", "search_text", "schema_version"})
        )


class CurrentCardDetailResponse(ApiModel):
    product_id: str
    product_name: str
    card_last_four: str
    card_tier: str
    payment_type: str
    opened_on: date
    summary: str
    features: list[str]
    spend_categories: list[SpendCategory]
    controls: list[str]
    integrations: list[str]
    reward_type: str
    reward_unit: str
    base_reward_rate: Decimal
    reward_summary: str
    reward_details: list[str]
    welcome_offer_summary: str
    welcome_bonus_points: int
    welcome_bonus_value_amount: Decimal
    welcome_bonus_spend_amount: Decimal
    welcome_bonus_spend_months: int
    annual_fee_amount: Money
    additional_card_fee_amount: Decimal
    foreign_transaction_fee_percent: Decimal
    balance_transfer_fee_percent: Decimal
    cash_advance_fee_percent: Decimal
    late_payment_fee_amount: Decimal
    returned_payment_fee_amount: Decimal
    minimum_interest_charge_amount: Decimal
    purchase_apr_min_percent: Decimal | None
    purchase_apr_max_percent: Decimal | None
    intro_purchase_apr_percent: Decimal | None
    intro_purchase_apr_months: int
    balance_transfer_apr_percent: Decimal | None
    intro_balance_transfer_apr_percent: Decimal | None
    intro_balance_transfer_months: int
    cash_advance_apr_percent: Decimal | None
    penalty_apr_percent: Decimal | None
    grace_period_days: int
    fee_terms: list[str]
    travel_benefits: list[str]
    protection_benefits: list[str]
    credit_limit_terms: str
    terms_summary: str
    tradeoffs: list[str]
    disclosures: list[str]

    @classmethod
    def from_snapshot(cls, card: CurrentCardSnapshot) -> CurrentCardDetailResponse:
        return cls.model_validate(card.model_dump())


class RecommendationResponse(ApiModel):
    recommendation_id: str
    session_id: str
    account_id: str
    catalog_version: str
    created_at: datetime
    status: str
    items: list[RecommendationItem]

    @classmethod
    def from_recommendation(
        cls,
        recommendation: RecommendationSet,
    ) -> RecommendationResponse:
        return cls.model_validate(
            recommendation.model_dump(
                exclude={
                    "schema_version",
                    "tenant_id",
                    "subject_id",
                    "query_fingerprint",
                }
            )
        )


class CreateConsentEventRequest(ApiModel):
    session_id: str = Field(min_length=3, max_length=128)
    recommendation_id: str = Field(min_length=3, max_length=128)
    product_ids: list[str] = Field(min_length=1, max_length=3)
    channel: Literal["ui"]
    confirmed: Literal[True]

    @field_validator("product_ids")
    @classmethod
    def require_unique_products(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Product identifiers must be unique")
        return values


class ConsentEventResponse(ApiModel):
    consent_event_id: str
    session_id: str
    account_id: str
    recommendation_id: str
    product_ids: list[str]
    actor: Literal["customer"]
    channel: Literal["ui"]
    consent_text: str
    disclosure_versions: list[str]
    consented_at: datetime
    expires_at: datetime

    @classmethod
    def from_event(cls, consent: ConsentEvent) -> ConsentEventResponse:
        return cls.model_validate(
            consent.model_dump(exclude={"schema_version", "tenant_id", "subject_id", "used_at"})
        )


class CreateReferralRequest(ApiModel):
    session_id: str = Field(min_length=3, max_length=128)
    recommendation_id: str = Field(min_length=3, max_length=128)
    selected_product_ids: list[str] = Field(min_length=1, max_length=3)
    customer_goals: list[Goal] = Field(min_length=1, max_length=7)
    consent_event_id: str = Field(min_length=3, max_length=128)
    disclosure_versions: list[str] = Field(min_length=1, max_length=8)
    preferred_follow_up_channel: Literal["secure_message", "relationship_manager"]


class ReferralResponse(ApiModel):
    referral_id: str
    company_id: str
    account_id: str
    session_id: str
    recommendation_id: str
    selected_product_ids: list[str]
    customer_goals: list[Goal]
    consent_event_id: str
    consent_channel: str
    disclosure_versions: list[str]
    preferred_follow_up_channel: str
    status: str
    created_at: datetime
    expires_at: datetime

    @classmethod
    def from_record(cls, referral: ReferralRecord) -> ReferralResponse:
        return cls.model_validate(
            referral.model_dump(
                exclude={
                    "schema_version",
                    "tenant_id",
                    "subject_id",
                    "consent_text",
                    "consented_at",
                    "updated_at",
                }
            )
        )


def get_data_resources(request: Request) -> MidmarketCardsDataResources:
    resources = getattr(request.app.state, "midmarket_cards_data_resources", None)
    if not isinstance(resources, MidmarketCardsDataResources):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "dependency_unavailable",
                "message": "Commercial-card data services are unavailable",
            },
        )
    return resources


DataResourcesDependency = Annotated[
    MidmarketCardsDataResources,
    Depends(get_data_resources),
]


async def _authorize(
    authority: SessionAuthority,
    *,
    session_id: str,
    principal: Principal,
) -> SessionBinding:
    try:
        return await authority.authorize_session(session_id, principal=principal)
    except SessionAuthorizationError as exc:
        raise ResourceNotFoundError("Session was not found") from exc


def _resolve_company(catalog: DemoCompanyCatalog, binding: SessionBinding):
    return catalog.resolve(binding.account_id)


@router.get(
    "/demo-companies",
    response_model=list[DemoCompanyResponse],
    tags=["Mid-Market Cards"],
)
async def list_demo_companies(
    _principal: PrincipalDependency,
    catalog: DemoCatalogDependency,
) -> list[DemoCompanyResponse]:
    """List bounded synthetic selectors without source owner or account data."""
    return [
        DemoCompanyResponse(
            account_id=company.account_id,
            company_id=company.company_id,
            company_name=company.company_name,
            customer_name=company.customer_name,
            customer_role=company.customer_role,
        )
        for company in catalog.list_safe()
    ]


@router.get(
    "/sessions/{session_id}",
    response_model=SessionProjectionResponse,
    tags=["Mid-Market Cards"],
)
async def get_session(
    session_id: str,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    projection: ProjectionStoreDependency,
) -> SessionProjectionResponse:
    """Rehydrate only retained display-safe projection data for an owned session."""
    binding = await _authorize(authority, session_id=session_id, principal=principal)
    try:
        replay = await projection.replay(binding, cursor=None, limit=100, block_ms=0)
    except ProjectionCursorError as exc:
        raise ResourceNotFoundError("Session was not found") from exc
    return SessionProjectionResponse(
        session_id=binding.session_id,
        account_id=binding.account_id,
        scenario=binding.scenario,
        orchestration_mode=binding.orchestration_mode,
        expires_at=binding.expires_at,
        cursor=replay.cursor,
        gap=replay.gap,
        events=[
            ProjectionContract.model_validate(item.event.client_value()) for item in replay.events
        ],
    )


@router.get(
    "/sessions/{session_id}/account-summary",
    response_model=AccountSummaryResponse,
    tags=["Mid-Market Cards"],
)
async def get_account_summary(
    session_id: str,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    catalog: DemoCatalogDependency,
    resources: DataResourcesDependency,
) -> AccountSummaryResponse:
    """Read a safe account summary only after owner/session/account authorization."""
    binding = await _authorize(authority, session_id=session_id, principal=principal)
    company = _resolve_company(catalog, binding)
    account = await get_effective_account(
        context=FeeCreditContext(
            tenant_id=binding.tenant_id,
            subject_id=binding.subject,
            session_id=binding.session_id,
            account_id=binding.account_id,
            account_source_tenant_id=company.source_tenant_id,
            account_source_subject_id=company.source_subject_id,
        ),
        accounts=resources.accounts,
        credits=resources.fee_credits,
    )
    return AccountSummaryResponse.from_profile(account)


@router.get(
    "/products/{product_id}",
    response_model=ProductDetailResponse,
    tags=["Mid-Market Cards"],
)
async def get_product(
    product_id: str,
    session_id: Annotated[str, Query(alias="sessionId", min_length=3, max_length=128)],
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    resources: DataResourcesDependency,
) -> ProductDetailResponse:
    """Read current fictional product detail only for an active owned session."""
    await _authorize(authority, session_id=session_id, principal=principal)
    product = await resources.products.get_product(product_id, as_of=datetime.now(UTC))
    return ProductDetailResponse.from_product(product)


@router.get(
    "/recommendations/{recommendation_id}",
    response_model=RecommendationResponse,
    tags=["Mid-Market Cards"],
)
async def get_recommendation(
    recommendation_id: str,
    session_id: Annotated[str, Query(alias="sessionId", min_length=3, max_length=128)],
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    resources: DataResourcesDependency,
) -> RecommendationResponse:
    """Read one recommendation only through its complete owner/session tuple."""
    binding = await _authorize(authority, session_id=session_id, principal=principal)
    recommendation = await resources.recommendations.get_owned(
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
        recommendation_id=recommendation_id,
    )
    if recommendation is None or recommendation.account_id != binding.account_id:
        raise ResourceNotFoundError("Recommendation was not found")
    return RecommendationResponse.from_recommendation(recommendation)


@router.post(
    "/consent-events",
    response_model=ConsentEventResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Mid-Market Cards"],
)
async def create_consent_event(
    body: CreateConsentEventRequest,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    resources: DataResourcesDependency,
) -> ConsentEventResponse:
    """Issue short-lived UI consent bound to the exact owned recommendation and products."""
    binding = await _authorize(authority, session_id=body.session_id, principal=principal)
    recommendation = await resources.recommendations.get_owned(
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
        recommendation_id=body.recommendation_id,
    )
    if recommendation is None or recommendation.account_id != binding.account_id:
        raise ResourceNotFoundError("Recommendation was not found")
    recommended = {item.product_id for item in recommendation.items}
    if not set(body.product_ids) <= recommended:
        raise ConsentValidationError("Consent products do not match the recommendation")

    now = datetime.now(UTC)
    consent = ConsentEvent(
        consent_event_id=f"consent_{uuid.uuid4().hex}",
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
        account_id=binding.account_id,
        recommendation_id=body.recommendation_id,
        product_ids=sorted(body.product_ids),
        actor="customer",
        channel=body.channel,
        consent_text=_CONSENT_TEXT,
        disclosure_versions=[_DISCLOSURE_VERSION],
        consented_at=now,
        expires_at=now + timedelta(minutes=15),
    )
    await resources.consents.create(consent, now=now)
    return ConsentEventResponse.from_event(consent)


@router.post(
    "/referrals",
    response_model=ReferralResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Mid-Market Cards"],
)
async def create_referral_resource(
    body: CreateReferralRequest,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    catalog: DemoCatalogDependency,
    resources: DataResourcesDependency,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=160),
    ],
) -> ReferralResponse:
    """Create an idempotent, non-binding referral after exact one-use consent."""
    binding = await _authorize(authority, session_id=body.session_id, principal=principal)
    company = _resolve_company(catalog, binding)
    request = ReferralRequest(
        recommendation_id=body.recommendation_id,
        selected_product_ids=body.selected_product_ids,
        customer_goals=body.customer_goals,
        consent_event_id=body.consent_event_id,
        disclosure_versions=body.disclosure_versions,
        preferred_follow_up_channel=body.preferred_follow_up_channel,
    )
    referral = await create_referral(
        context=ReferralContext(
            tenant_id=binding.tenant_id,
            subject_id=binding.subject,
            company_id=company.company_id,
            account_id=binding.account_id,
            session_id=binding.session_id,
        ),
        request=request,
        idempotency_key=idempotency_key,
        recommendations=resources.recommendations,
        consents=resources.consents,
        referrals=resources.referrals,
        now=datetime.now(UTC),
    )
    return ReferralResponse.from_record(referral)


@router.get(
    "/referrals/{referral_id}",
    response_model=ReferralResponse,
    tags=["Mid-Market Cards"],
)
async def get_referral_resource(
    referral_id: str,
    session_id: Annotated[str, Query(alias="sessionId", min_length=3, max_length=128)],
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    resources: DataResourcesDependency,
) -> ReferralResponse:
    """Read one safe referral receipt through its complete owner/session tuple."""
    binding = await _authorize(authority, session_id=session_id, principal=principal)
    referral = await resources.referrals.get_owned(
        referral_id=referral_id,
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
    )
    if referral is None or referral.account_id != binding.account_id:
        raise ResourceNotFoundError("Referral was not found")
    return ReferralResponse.from_record(referral)


__all__ = ["router"]
