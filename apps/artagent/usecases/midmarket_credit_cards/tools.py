"""Trusted-context tools for the commercial cards vertical."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from apps.artagent.backend.registries.toolstore.registry import (
    ToolExecutionContext,
    register_tool,
)
from pydantic import Field, ValidationError

from .backend.api.resources import (
    AccountSummaryResponse,
    CurrentCardDetailResponse,
    ProductDetailResponse,
    RecommendationResponse,
    ReferralResponse,
)
from .backend.application.fee_credits import FeeCreditContext, credit_assessed_fee
from .backend.application.recommendations import (
    RecommendationContext,
    create_recommendations,
)
from .backend.application.referrals import ReferralContext, create_referral
from .backend.domain.errors import (
    ConsentValidationError,
    DependencyUnavailableError,
    IdempotencyConflictError,
    ResourceNotFoundError,
)
from .backend.domain.models import (
    CommercialCardNeeds,
    ContractModel,
    Identifier,
    ReferralRequest,
)
from .backend.projection_publisher import ProjectionPublisher
from .backend.resources import MidmarketCardsDataResources

_TAGS = {"banking", "commercial_cards", "midmarket"}

ACCOUNT_GET_SCHEMA: dict[str, Any] = {
    "name": "midmarket_card_account_get",
    "description": (
        "Get the display-safe synthetic commercial-card account bound to the current "
        "authorized session. The account and owner cannot be selected by the model."
    ),
    "parameters": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}


class ProductCompareArguments(ContractModel):
    product_ids: list[Identifier] = Field(min_length=2, max_length=3)


class CurrentCardCompareArguments(ContractModel):
    product_ids: list[Identifier] = Field(min_length=1, max_length=2)


class FeeCreditArguments(ContractModel):
    fee_id: Identifier


class ReferralArguments(ReferralRequest):
    pass


def _tool_schema(name: str, description: str, model: type[ContractModel]) -> dict[str, Any]:
    parameters = model.model_json_schema(by_alias=True)
    parameters.pop("title", None)
    parameters["additionalProperties"] = False
    return {"name": name, "description": description, "parameters": parameters}


PRODUCTS_SEARCH_SCHEMA = _tool_schema(
    "midmarket_card_products_search",
    "Search only the mid-market commercial-card catalog using validated needs.",
    CommercialCardNeeds,
)
FEE_CREDIT_SCHEMA = _tool_schema(
    "midmarket_card_fee_credit",
    (
        "Credit one posted fee on the synthetic account bound to the current demo session. "
        "Use only after the caller explicitly asks to remove or credit an exact fee returned "
        "by midmarket_card_account_get."
    ),
    FeeCreditArguments,
)
RECOMMENDATIONS_CREATE_SCHEMA = _tool_schema(
    "midmarket_card_recommendations_create",
    (
        "Create and retain an explainable deterministic top-three recommendation for "
        "the account bound to the current session."
    ),
    CommercialCardNeeds,
)
PRODUCTS_COMPARE_SCHEMA = _tool_schema(
    "midmarket_card_products_compare",
    "Compare two or three catalog products using current grounded terms.",
    ProductCompareArguments,
)
CURRENT_CARD_COMPARE_SCHEMA = _tool_schema(
    "midmarket_card_current_card_compare",
    (
        "Compare the caller's existing current card on the session-bound account "
        "against one or two catalog products using current grounded terms. Use this "
        "when the caller asks how their current or existing card compares to a new "
        "product."
    ),
    CurrentCardCompareArguments,
)
REFERRAL_CREATE_SCHEMA = _tool_schema(
    "midmarket_card_referral_create",
    (
        "Create a non-binding follow-up from an exact server-issued consent event. "
        "Never call this tool without a consentEventId returned by the UI or voice "
        "confirmation boundary."
    ),
    ReferralArguments,
)


def _resources(context: ToolExecutionContext) -> MidmarketCardsDataResources:
    resources = context.repositories
    if not isinstance(resources, MidmarketCardsDataResources):
        raise RuntimeError("Commercial-card data services are unavailable")
    return resources


async def _publish_state(
    context: ToolExecutionContext,
    *,
    path: str,
    value: dict[str, Any],
) -> None:
    publisher = context.projection
    if isinstance(publisher, ProjectionPublisher):
        await publisher.state_delta(
            [{"op": "replace", "path": path, "value": value}],
            turn_id=context.turn_id,
        )


async def _publish_custom(
    context: ToolExecutionContext,
    *,
    name: str,
    value: dict[str, Any],
) -> None:
    publisher = context.projection
    if isinstance(publisher, ProjectionPublisher):
        await publisher.custom(name, {"version": 1, **value}, turn_id=context.turn_id)


def _invalid_arguments() -> dict[str, Any]:
    return {
        "success": False,
        "code": "invalid_arguments",
        "message": "The commercial-card request fields are invalid.",
        "data": None,
    }


def _business_failure(exc: Exception) -> dict[str, Any]:
    code = getattr(exc, "code", "request_rejected")
    return {
        "success": False,
        "code": code,
        "message": str(exc),
        "data": None,
    }


async def midmarket_card_account_get(
    _arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Read only the synthetic account selected by the authorized session."""
    resources = _resources(context)
    company = resources.catalog.resolve(context.account_id)
    account = await resources.accounts.get_owned_account(
        tenant_id=company.source_tenant_id,
        subject_id=company.source_subject_id,
        account_id=context.account_id,
    )
    await _publish_state(
        context,
        path="/account",
        value={
            "resourceId": account.account_id,
            "resourceVersion": int(account.as_of.timestamp()),
        },
    )
    return {
        "success": True,
        "code": "account_loaded",
        "message": "Synthetic commercial-card account loaded.",
        "data": AccountSummaryResponse.from_profile(account).model_dump(
            mode="json",
            by_alias=True,
        ),
    }


async def midmarket_card_fee_credit(
    raw_arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Credit one exact posted fee within the current synthetic demo session."""
    try:
        arguments = FeeCreditArguments.model_validate(raw_arguments)
    except ValidationError:
        return _invalid_arguments()
    resources = _resources(context)
    company = resources.catalog.resolve(context.account_id)
    try:
        credit, account, created = await credit_assessed_fee(
            context=FeeCreditContext(
                tenant_id=context.tenant_id,
                subject_id=context.subject,
                session_id=context.session_id,
                account_id=context.account_id,
                account_source_tenant_id=company.source_tenant_id,
                account_source_subject_id=company.source_subject_id,
            ),
            fee_id=arguments.fee_id,
            accounts=resources.accounts,
            credits=resources.fee_credits,
            credited_at=datetime.now(UTC),
        )
    except DependencyUnavailableError:
        raise
    except (IdempotencyConflictError, ResourceNotFoundError) as exc:
        return _business_failure(exc)
    await _publish_state(
        context,
        path="/account",
        value={
            "resourceId": account.account_id,
            "resourceVersion": int(account.as_of.timestamp()),
        },
    )
    return {
        "success": True,
        "code": "fee_credited" if created else "fee_already_credited",
        "message": "Synthetic fee credited for this demo session.",
        "data": {
            "feeId": credit.fee_id,
            "feeType": credit.fee_type.value,
            "amount": credit.amount.model_dump(mode="json", by_alias=True),
            "status": "credited",
            "creditedAt": credit.credited_at.isoformat(),
        },
    }


async def midmarket_card_products_search(
    arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Search the fixed fictional catalog without exposing query or source internals."""
    resources = _resources(context)
    try:
        needs = CommercialCardNeeds.model_validate(arguments)
    except ValidationError:
        return _invalid_arguments()
    candidates = await resources.products.search(needs, as_of=datetime.now(UTC).date())
    await _publish_custom(
        context,
        name="product_search_completed",
        value={"candidateCount": len(candidates)},
    )
    return {
        "success": True,
        "code": "products_found" if candidates else "products_not_found",
        "message": (
            "Commercial-card products found."
            if candidates
            else "No products matched the validated needs."
        ),
        "data": {
            "candidateCount": len(candidates),
            "candidates": [
                candidate.model_dump(
                    mode="json",
                    by_alias=True,
                    exclude={"source_urn", "retrieval_score"},
                )
                for candidate in candidates
            ],
        },
    }


async def midmarket_card_recommendations_create(
    arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Create one owner-bound reproducible recommendation from validated needs."""
    resources = _resources(context)
    try:
        needs = CommercialCardNeeds.model_validate(arguments)
    except ValidationError:
        return _invalid_arguments()
    company = resources.catalog.resolve(context.account_id)
    recommendation = await create_recommendations(
        context=RecommendationContext(
            tenant_id=context.tenant_id,
            subject_id=context.subject,
            session_id=context.session_id,
            account_id=context.account_id,
            account_source_tenant_id=company.source_tenant_id,
            account_source_subject_id=company.source_subject_id,
        ),
        recommendation_id=f"recommendation_{uuid.uuid4().hex}",
        needs=needs,
        accounts=resources.accounts,
        products=resources.products,
        recommendations=resources.recommendations,
        created_at=datetime.now(UTC),
    )
    await _publish_state(
        context,
        path="/recommendation",
        value={
            "resourceId": recommendation.recommendation_id,
            "resourceVersion": int(recommendation.created_at.timestamp()),
        },
    )
    return {
        "success": True,
        "code": "recommendation_created",
        "message": "Explainable product recommendation created.",
        "data": RecommendationResponse.from_recommendation(recommendation).model_dump(
            mode="json",
            by_alias=True,
        ),
    }


async def midmarket_card_products_compare(
    raw_arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Load current display-safe terms for two or three distinct products."""
    try:
        arguments = ProductCompareArguments.model_validate(raw_arguments)
    except ValidationError:
        return _invalid_arguments()
    if len(arguments.product_ids) != len(set(arguments.product_ids)):
        return {
            "success": False,
            "code": "invalid_product_selection",
            "message": "Choose two or three distinct products.",
            "data": None,
        }
    resources = _resources(context)
    now = datetime.now(UTC)
    try:
        products = [
            await resources.products.get_product(product_id, as_of=now)
            for product_id in arguments.product_ids
        ]
    except ResourceNotFoundError as exc:
        return _business_failure(exc)
    await _publish_custom(
        context,
        name="product_comparison_completed",
        value={"productIds": arguments.product_ids},
    )
    return {
        "success": True,
        "code": "products_compared",
        "message": "Current product terms loaded for comparison.",
        "data": {
            "productIds": arguments.product_ids,
            "products": [
                ProductDetailResponse.from_product(product).model_dump(
                    mode="json",
                    by_alias=True,
                )
                for product in products
            ],
        },
    }


async def midmarket_card_current_card_compare(
    raw_arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Compare the session-bound current card against one or two catalog products."""
    try:
        arguments = CurrentCardCompareArguments.model_validate(raw_arguments)
    except ValidationError:
        return _invalid_arguments()
    if len(arguments.product_ids) != len(set(arguments.product_ids)):
        return {
            "success": False,
            "code": "invalid_product_selection",
            "message": "Choose one or two distinct products to compare.",
            "data": None,
        }
    resources = _resources(context)
    company = resources.catalog.resolve(context.account_id)
    account = await resources.accounts.get_owned_account(
        tenant_id=company.source_tenant_id,
        subject_id=company.source_subject_id,
        account_id=context.account_id,
    )
    now = datetime.now(UTC)
    try:
        products = [
            await resources.products.get_product(product_id, as_of=now)
            for product_id in arguments.product_ids
        ]
    except ResourceNotFoundError as exc:
        return _business_failure(exc)
    current_cards = [
        CurrentCardDetailResponse.from_snapshot(card).model_dump(mode="json", by_alias=True)
        for card in account.current_cards
    ]
    await _publish_custom(
        context,
        name="current_card_comparison_completed",
        value={
            "productIds": arguments.product_ids,
            "currentCardProductIds": [card.product_id for card in account.current_cards],
        },
    )
    return {
        "success": True,
        "code": "current_card_compared",
        "message": "Current card and catalog product terms loaded for comparison.",
        "data": {
            "productIds": arguments.product_ids,
            "currentCards": current_cards,
            "products": [
                ProductDetailResponse.from_product(product).model_dump(
                    mode="json",
                    by_alias=True,
                )
                for product in products
            ],
        },
    }


def _referral_idempotency_key(
    context: ToolExecutionContext,
    request: ReferralRequest,
) -> str:
    canonical = json.dumps(
        {
            "sessionId": context.session_id,
            "consentEventId": request.consent_event_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"tool_{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


async def midmarket_card_referral_create(
    raw_arguments: dict[str, Any],
    *,
    context: ToolExecutionContext,
) -> dict[str, Any]:
    """Consume exact server-issued consent to create a non-binding referral."""
    resources = _resources(context)
    company = resources.catalog.resolve(context.account_id)
    try:
        arguments = ReferralArguments.model_validate(raw_arguments)
    except ValidationError:
        return _invalid_arguments()
    request = ReferralRequest.model_validate(arguments.model_dump())
    try:
        referral = await create_referral(
            context=ReferralContext(
                tenant_id=context.tenant_id,
                subject_id=context.subject,
                company_id=company.company_id,
                account_id=context.account_id,
                session_id=context.session_id,
            ),
            request=request,
            idempotency_key=_referral_idempotency_key(context, request),
            recommendations=resources.recommendations,
            consents=resources.consents,
            referrals=resources.referrals,
            now=datetime.now(UTC),
        )
    except DependencyUnavailableError:
        raise
    except (ConsentValidationError, IdempotencyConflictError, ResourceNotFoundError) as exc:
        return _business_failure(exc)
    await _publish_state(
        context,
        path="/referral",
        value={
            "resourceId": referral.referral_id,
            "resourceVersion": int(referral.updated_at.timestamp()),
        },
    )
    return {
        "success": True,
        "code": "referral_created",
        "message": "Non-binding product follow-up requested.",
        "data": ReferralResponse.from_record(referral).model_dump(
            mode="json",
            by_alias=True,
        ),
    }


register_tool(
    "midmarket_card_account_get",
    ACCOUNT_GET_SCHEMA,
    midmarket_card_account_get,
    tags=_TAGS,
)
register_tool(
    "midmarket_card_fee_credit",
    FEE_CREDIT_SCHEMA,
    midmarket_card_fee_credit,
    tags=_TAGS,
)

register_tool(
    "midmarket_card_products_search",
    PRODUCTS_SEARCH_SCHEMA,
    midmarket_card_products_search,
    tags=_TAGS,
)
register_tool(
    "midmarket_card_recommendations_create",
    RECOMMENDATIONS_CREATE_SCHEMA,
    midmarket_card_recommendations_create,
    tags=_TAGS,
)
register_tool(
    "midmarket_card_products_compare",
    PRODUCTS_COMPARE_SCHEMA,
    midmarket_card_products_compare,
    tags=_TAGS,
)
register_tool(
    "midmarket_card_current_card_compare",
    CURRENT_CARD_COMPARE_SCHEMA,
    midmarket_card_current_card_compare,
    tags=_TAGS,
)
register_tool(
    "midmarket_card_referral_create",
    REFERRAL_CREATE_SCHEMA,
    midmarket_card_referral_create,
    tags=_TAGS,
)

TOOL_NAMES: tuple[str, ...] = (
    "midmarket_card_account_get",
    "midmarket_card_fee_credit",
    "midmarket_card_products_search",
    "midmarket_card_recommendations_create",
    "midmarket_card_products_compare",
    "midmarket_card_current_card_compare",
    "midmarket_card_referral_create",
)

__all__ = [
    "ACCOUNT_GET_SCHEMA",
    "CURRENT_CARD_COMPARE_SCHEMA",
    "FEE_CREDIT_SCHEMA",
    "PRODUCTS_COMPARE_SCHEMA",
    "PRODUCTS_SEARCH_SCHEMA",
    "RECOMMENDATIONS_CREATE_SCHEMA",
    "REFERRAL_CREATE_SCHEMA",
    "TOOL_NAMES",
    "midmarket_card_account_get",
    "midmarket_card_current_card_compare",
    "midmarket_card_fee_credit",
    "midmarket_card_products_compare",
    "midmarket_card_products_search",
    "midmarket_card_recommendations_create",
    "midmarket_card_referral_create",
]
