"""Typed hybrid retrieval for the fictional commercial-card product catalog."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import date, datetime, timezone
from typing import Any, Protocol

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError as AzureResourceNotFoundError
from azure.search.documents.models import VectorizedQuery

from ..domain.errors import DependencyUnavailableError, ResourceNotFoundError
from ..domain.models import CommercialCardNeeds, CommercialCardProduct, ProductSearchCandidate
from ..observability import observe_operation
from ..seed.specification import EMBEDDING_DIMENSIONS

_SELECT_FIELDS = [
    "productId",
    "name",
    "category",
    "cardTier",
    "paymentType",
    "summary",
    "idealFor",
    "features",
    "spendCategories",
    "controls",
    "integrations",
    "rewardType",
    "rewardUnit",
    "baseRewardRate",
    "rewardDetails",
    "welcomeOfferSummary",
    "welcomeBonusValueAmount",
    "annualFeeAmount",
    "additionalCardFeeAmount",
    "foreignTransactionFeePercent",
    "purchaseAprMinPercent",
    "purchaseAprMaxPercent",
    "introPurchaseAprPercent",
    "introPurchaseAprMonths",
    "feeDetails",
    "travelBenefits",
    "protectionBenefits",
    "termsSummary",
    "tradeoffs",
    "disclosures",
    "effectiveFrom",
    "catalogVersion",
    "termsVersion",
    "sourceUrn",
]
_PRODUCT_FIELDS = [
    "productId",
    "name",
    "category",
    "cardTier",
    "paymentType",
    "segment",
    "summary",
    "idealFor",
    "features",
    "spendCategories",
    "controls",
    "integrations",
    "rewardType",
    "rewardUnit",
    "baseRewardRate",
    "rewardDetails",
    "welcomeOfferSummary",
    "welcomeBonusPoints",
    "welcomeBonusValueAmount",
    "welcomeBonusSpendAmount",
    "welcomeBonusSpendMonths",
    "annualFeeAmount",
    "additionalCardFeeAmount",
    "foreignTransactionFeePercent",
    "balanceTransferFeePercent",
    "cashAdvanceFeePercent",
    "latePaymentFeeAmount",
    "returnedPaymentFeeAmount",
    "minimumInterestChargeAmount",
    "purchaseAprMinPercent",
    "purchaseAprMaxPercent",
    "introPurchaseAprPercent",
    "introPurchaseAprMonths",
    "balanceTransferAprPercent",
    "introBalanceTransferAprPercent",
    "introBalanceTransferMonths",
    "cashAdvanceAprPercent",
    "penaltyAprPercent",
    "gracePeriodDays",
    "feeDetails",
    "travelBenefits",
    "protectionBenefits",
    "creditLimitTerms",
    "feeScheduleComplete",
    "interestTermsComplete",
    "eligibleRevenueBands",
    "termsSummary",
    "tradeoffs",
    "disclosures",
    "active",
    "effectiveFrom",
    "effectiveTo",
    "catalogVersion",
    "termsVersion",
    "sourceUrn",
    "searchText",
]
# searchText and searchVector are indexed but not retrievable, so they cannot be
# requested in a $select; exclude them from the exact-read projection.
_GET_DOCUMENT_FIELDS = [
    field for field in _PRODUCT_FIELDS if field not in {"searchText", "searchVector"}
]


class SearchDocumentsClient(Protocol):
    async def search(self, search_text: str | None = None, **kwargs: Any) -> Any: ...

    async def get_document(self, *, key: str, selected_fields: list[str]) -> dict[str, Any]: ...


class QueryEmbeddingProvider(Protocol):
    async def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


def _escape_odata(value: str) -> str:
    return value.replace("'", "''")


def build_search_text(needs: CommercialCardNeeds) -> str:
    """Build bounded search text exclusively from validated structured need fields."""
    values = [
        *(goal.value.replace("_", " ") for goal in needs.primary_goals),
        *(category.value for category in needs.spend_categories),
        *needs.required_controls,
        *needs.required_integrations,
    ]
    if needs.reward_preference != "unknown":
        values.append(needs.reward_preference)
    if needs.payment_preference != "unknown":
        values.append(needs.payment_preference.replace("_", " "))
    if needs.cross_border_spend is True or needs.international_travel is True:
        values.append("no foreign transaction fee")
    return " ".join(dict.fromkeys(value.strip() for value in values if value.strip()))[:1000]


def build_product_filter(needs: CommercialCardNeeds, *, as_of: date) -> str:
    """Construct an escaped status/date/segment filter; callers cannot supply OData."""
    timestamp = datetime.combine(as_of, datetime.min.time(), tzinfo=timezone.utc).isoformat()
    clauses = [
        "active eq true",
        "segment eq 'midmarket'",
        f"effectiveFrom le {timestamp}",
        f"(effectiveTo eq null or effectiveTo gt {timestamp})",
    ]
    if needs.explicit_product_ids:
        identifiers = ",".join(_escape_odata(value) for value in needs.explicit_product_ids)
        clauses.append(f"search.in(productId, '{identifiers}', ',')")
    if needs.excluded_product_ids:
        identifiers = ",".join(_escape_odata(value) for value in needs.excluded_product_ids)
        clauses.append(f"not search.in(productId, '{identifiers}', ',')")
    for requirement in [*needs.required_controls, *needs.required_integrations]:
        escaped = _escape_odata(requirement)
        clauses.append(
            "(controls/any(value: value eq '"
            f"{escaped}') or integrations/any(value: value eq '{escaped}') or "
            f"features/any(value: value eq '{escaped}'))"
        )
    return " and ".join(clauses)


class ProductSearchRepository:
    """Use shared clients to return only bounded product candidate contracts."""

    def __init__(
        self,
        client: SearchDocumentsClient,
        embeddings: QueryEmbeddingProvider,
        *,
        candidate_count: int = 8,
        timeout_seconds: float = 5.0,
    ) -> None:
        if not 1 <= candidate_count <= 8:
            raise ValueError("Search candidate count must be between one and eight")
        if timeout_seconds <= 0:
            raise ValueError("Search timeout must be positive")
        self._client = client
        self._embeddings = embeddings
        self._candidate_count = candidate_count
        self._timeout_seconds = timeout_seconds

    async def get_product(
        self,
        product_id: str,
        *,
        as_of: datetime,
    ) -> CommercialCardProduct:
        """Return one current fictional product through an explicit field allowlist."""
        try:
            with observe_operation("search") as operation:
                try:
                    raw = await asyncio.wait_for(
                        self._client.get_document(
                            key=product_id,
                            selected_fields=_GET_DOCUMENT_FIELDS,
                        ),
                        timeout=self._timeout_seconds,
                    )
                except AzureResourceNotFoundError:
                    operation.fail(code="resource_not_found")
                    raise
                except HttpResponseError:
                    operation.fail(code="dependency_unavailable")
                    raise
                operation.set_result(code="product_loaded", result_count=1)
        except AzureResourceNotFoundError as exc:
            raise ResourceNotFoundError("Product was not found") from exc
        except (HttpResponseError, asyncio.TimeoutError) as exc:
            raise DependencyUnavailableError("Product search is temporarily unavailable") from exc
        payload = {field: raw[field] for field in _PRODUCT_FIELDS if field in raw}
        payload["fictional"] = True
        # searchText is not retrievable from the index; the detail view never
        # exposes it, so synthesize a valid placeholder for model validation.
        payload.setdefault("searchText", payload.get("summary") or payload.get("name") or "product")
        product = CommercialCardProduct.model_validate(payload)
        effective_as_of = as_of.astimezone(timezone.utc)
        if (
            not product.active
            or product.effective_from > effective_as_of
            or (product.effective_to is not None and product.effective_to <= effective_as_of)
        ):
            raise ResourceNotFoundError("Product was not found")
        return product

    async def search(
        self,
        needs: CommercialCardNeeds,
        *,
        as_of: date,
    ) -> list[ProductSearchCandidate]:
        query_text = build_search_text(needs)
        if not query_text:
            return []
        try:
            with observe_operation("embedding") as embedding_operation:
                vectors = await asyncio.wait_for(
                    self._embeddings.embed([query_text]),
                    timeout=self._timeout_seconds,
                )
                if len(vectors) != 1 or len(vectors[0]) != EMBEDDING_DIMENSIONS:
                    embedding_operation.fail(code="dependency_unavailable")
                    raise DependencyUnavailableError(
                        "Product search is temporarily unavailable"
                    )
                embedding_operation.set_result(code="embedding_created", result_count=1)
        except asyncio.TimeoutError as exc:
            raise DependencyUnavailableError("Product search is temporarily unavailable") from exc
        vector_query = VectorizedQuery(
            vector=list(vectors[0]),
            k_nearest_neighbors=self._candidate_count,
            fields="searchVector",
        )
        async def execute_search() -> list[dict[str, Any]]:
            results = await self._client.search(
                search_text=query_text,
                vector_queries=[vector_query],
                filter=build_product_filter(needs, as_of=as_of),
                select=_SELECT_FIELDS,
                top=self._candidate_count,
            )
            return [dict(result) async for result in results]

        try:
            with observe_operation("search") as search_operation:
                try:
                    raw_results = await asyncio.wait_for(
                        execute_search(),
                        timeout=self._timeout_seconds,
                    )
                except HttpResponseError:
                    search_operation.fail(code="dependency_unavailable")
                    raise
                search_operation.set_result(
                    code="products_found" if raw_results else "products_not_found",
                    result_count=len(raw_results),
                )
        except (HttpResponseError, asyncio.TimeoutError) as exc:
            raise DependencyUnavailableError("Product search is temporarily unavailable") from exc
        if not raw_results:
            return []

        maximum_score = max(float(result.get("@search.score") or 0) for result in raw_results)
        if maximum_score <= 0:
            maximum_score = 1.0
        candidates: list[ProductSearchCandidate] = []
        for result in raw_results:
            effective_from = result["effectiveFrom"]
            if isinstance(effective_from, str):
                effective_from = datetime.fromisoformat(effective_from.replace("Z", "+00:00"))
            candidates.append(
                ProductSearchCandidate(
                    product_id=result["productId"],
                    name=result["name"],
                    category=result["category"],
                    card_tier=result["cardTier"],
                    payment_type=result["paymentType"],
                    summary=result["summary"],
                    ideal_for=result["idealFor"],
                    features=result["features"],
                    spend_categories=result.get("spendCategories", []),
                    controls=result.get("controls", []),
                    integrations=result.get("integrations", []),
                    reward_type=result["rewardType"],
                    reward_unit=result["rewardUnit"],
                    base_reward_rate=result["baseRewardRate"],
                    reward_details=result["rewardDetails"],
                    welcome_offer_summary=result["welcomeOfferSummary"],
                    welcome_bonus_value_amount=result["welcomeBonusValueAmount"],
                    annual_fee_amount=result["annualFeeAmount"],
                    additional_card_fee_amount=result["additionalCardFeeAmount"],
                    foreign_transaction_fee_percent=result[
                        "foreignTransactionFeePercent"
                    ],
                    purchase_apr_min_percent=result.get("purchaseAprMinPercent"),
                    purchase_apr_max_percent=result.get("purchaseAprMaxPercent"),
                    intro_purchase_apr_percent=result.get("introPurchaseAprPercent"),
                    intro_purchase_apr_months=result["introPurchaseAprMonths"],
                    fee_details=result["feeDetails"],
                    travel_benefits=result.get("travelBenefits", []),
                    protection_benefits=result.get("protectionBenefits", []),
                    terms_summary=result["termsSummary"],
                    tradeoffs=result["tradeoffs"],
                    disclosures=result["disclosures"],
                    catalog_version=result["catalogVersion"],
                    terms_version=result["termsVersion"],
                    terms_as_of=effective_from.date(),
                    source_urn=result["sourceUrn"],
                    retrieval_score=min(
                        1.0,
                        max(0.0, float(result.get("@search.score") or 0) / maximum_score),
                    ),
                )
            )
        return candidates


__all__ = [
    "ProductSearchRepository",
    "build_product_filter",
    "build_search_text",
]