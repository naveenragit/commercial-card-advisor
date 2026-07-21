"""Pure seed planning and Azure AI Search schema construction."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, time, timezone
from decimal import Decimal
from typing import Any

from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    HnswParameters,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    SearchableField,
    VectorSearch,
    VectorSearchAlgorithmMetric,
    VectorSearchProfile,
)

from ..domain.datasets import CuratedDataset, load_curated_dataset
from ..domain.models import CommercialCardProduct

SEARCH_INDEX_NAME = "midmarket-card-products-v2"
EMBEDDING_DIMENSIONS = 3072
VECTOR_ALGORITHM_NAME = "midmarket-cards-hnsw"
VECTOR_PROFILE_NAME = "midmarket-cards-vector"
ACCOUNT_COLLECTION_NAME = "midmarket_card_accounts"
REFERRAL_COLLECTION_NAME = "midmarket_card_referrals"
_ENVIRONMENT_ALIASES = {"dev": "development"}


@dataclass(frozen=True, slots=True)
class SeedPlan:
    """Validated, side-effect-free plan used by dry-run and live seed modes."""

    environment: str
    dataset_version: str
    account_count: int
    product_count: int
    account_fingerprint: str
    product_fingerprint: str
    index_name: str = SEARCH_INDEX_NAME
    account_collection: str = ACCOUNT_COLLECTION_NAME
    referral_collection: str = REFERRAL_COLLECTION_NAME


def _fingerprint(values: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(values)).encode("utf-8")).hexdigest()


def _wire_value(value: Any) -> Any:
    return getattr(value, "value", value)


def search_index_signature(index: SearchIndex) -> dict[str, Any]:
    """Return only immutable Search behavior used for compatibility checks."""
    fields = [
        {
            "name": field.name,
            "type": str(field.type),
            "key": bool(field.key),
            "searchable": bool(field.searchable),
            "filterable": bool(field.filterable),
            "sortable": bool(field.sortable),
            "facetable": bool(field.facetable),
            "hidden": bool(field.hidden),
            "stored": True if field.stored is None else field.stored,
            "dimensions": field.vector_search_dimensions,
            "profile": field.vector_search_profile_name,
        }
        for field in index.fields
    ]
    vector_search = index.vector_search
    algorithms = [] if vector_search is None else vector_search.algorithms
    profiles = [] if vector_search is None else vector_search.profiles
    return {
        "fields": sorted(fields, key=lambda field: field["name"]),
        "algorithms": sorted(
            (
                {
                    "name": algorithm.name,
                    "kind": _wire_value(algorithm.kind),
                    "metric": _wire_value(getattr(algorithm.parameters, "metric", None)),
                }
                for algorithm in algorithms
            ),
            key=lambda algorithm: algorithm["name"],
        ),
        "profiles": sorted(
            (
                {
                    "name": profile.name,
                    "algorithm": profile.algorithm_configuration_name,
                }
                for profile in profiles
            ),
            key=lambda profile: profile["name"],
        ),
    }


def build_seed_plan(environment: str, dataset: CuratedDataset | None = None) -> SeedPlan:
    """Validate the target environment and return a non-sensitive seed summary."""
    dataset = dataset or load_curated_dataset()
    requested_environment = environment.strip().casefold()
    normalized_environment = _ENVIRONMENT_ALIASES.get(
        requested_environment,
        requested_environment,
    )
    if normalized_environment not in dataset.manifest.environment_allowlist:
        allowed = ", ".join(dataset.manifest.environment_allowlist)
        raise ValueError(f"Target environment is not allowlisted; expected one of: {allowed}")

    return SeedPlan(
        environment=normalized_environment,
        dataset_version=dataset.manifest.dataset_version,
        account_count=len(dataset.accounts),
        product_count=len(dataset.products),
        account_fingerprint=_fingerprint([account.account_id for account in dataset.accounts]),
        product_fingerprint=_fingerprint([product.product_id for product in dataset.products]),
    )


def canonical_product_text(product: CommercialCardProduct) -> str:
    """Create one bounded canonical embedding input from approved product fields."""
    sections = (
        product.name,
        product.card_tier,
        product.payment_type.replace("_", " "),
        product.summary,
        "; ".join(product.ideal_for),
        "; ".join(product.features),
        "; ".join(category.value for category in product.spend_categories),
        "; ".join(product.controls),
        "; ".join(product.integrations),
        "; ".join(product.reward_details),
        product.welcome_offer_summary,
        "; ".join(product.fee_details),
        "; ".join(product.travel_benefits),
        "; ".join(product.protection_benefits),
        product.credit_limit_terms,
        product.terms_summary,
        "; ".join(product.tradeoffs),
    )
    return " | ".join(value for value in sections if value)[:4000]


def _product_fingerprint(product: CommercialCardProduct, embedding_deployment: str) -> str:
    payload = "\n".join(
        (
            product.product_id,
            product.catalog_version,
            product.terms_version,
            embedding_deployment,
            canonical_product_text(product),
        )
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def build_account_documents(dataset: CuratedDataset) -> list[dict[str, Any]]:
    """Project strict account contracts into stable MongoDB seed documents."""
    documents: list[dict[str, Any]] = []
    for account in dataset.accounts:
        document = account.model_dump(by_alias=True, mode="json")
        document["_id"] = account.account_id
        document["datasetVersion"] = dataset.manifest.dataset_version
        document["asOf"] = account.as_of.astimezone(timezone.utc)
        document["reviewDate"] = datetime.combine(
            account.review_date,
            time.min,
            tzinfo=timezone.utc,
        )
        documents.append(document)
    return documents


def build_search_documents(
    dataset: CuratedDataset,
    *,
    embedding_deployment: str,
    embeddings: dict[str, list[float]],
) -> list[dict[str, Any]]:
    """Project fictional products into the product-only Search document shape."""
    expected_ids = {product.product_id for product in dataset.products}
    if set(embeddings) != expected_ids:
        raise ValueError("Embedding results must match the curated product IDs exactly")

    documents: list[dict[str, Any]] = []
    for product in dataset.products:
        vector = embeddings[product.product_id]
        if len(vector) != EMBEDDING_DIMENSIONS:
            raise ValueError(f"Product embedding must contain {EMBEDDING_DIMENSIONS} dimensions")
        documents.append(
            {
                "productId": product.product_id,
                "name": product.name,
                "category": product.category,
                "cardTier": product.card_tier,
                "paymentType": product.payment_type,
                "segment": product.segment,
                "summary": product.summary,
                "idealFor": list(product.ideal_for),
                "features": list(product.features),
                "spendCategories": [value.value for value in product.spend_categories],
                "controls": list(product.controls),
                "integrations": list(product.integrations),
                "rewardType": product.reward_type,
                "rewardUnit": product.reward_unit,
                "baseRewardRate": float(Decimal(product.base_reward_rate)),
                "rewardDetails": list(product.reward_details),
                "welcomeOfferSummary": product.welcome_offer_summary,
                "welcomeBonusPoints": product.welcome_bonus_points,
                "welcomeBonusValueAmount": float(
                    Decimal(product.welcome_bonus_value_amount)
                ),
                "welcomeBonusSpendAmount": float(Decimal(product.welcome_bonus_spend_amount)),
                "welcomeBonusSpendMonths": product.welcome_bonus_spend_months,
                "annualFeeAmount": float(Decimal(product.annual_fee_amount)),
                "additionalCardFeeAmount": float(Decimal(product.additional_card_fee_amount)),
                "foreignTransactionFeePercent": float(
                    Decimal(product.foreign_transaction_fee_percent)
                ),
                "balanceTransferFeePercent": float(
                    Decimal(product.balance_transfer_fee_percent)
                ),
                "cashAdvanceFeePercent": float(Decimal(product.cash_advance_fee_percent)),
                "latePaymentFeeAmount": float(Decimal(product.late_payment_fee_amount)),
                "returnedPaymentFeeAmount": float(
                    Decimal(product.returned_payment_fee_amount)
                ),
                "minimumInterestChargeAmount": float(
                    Decimal(product.minimum_interest_charge_amount)
                ),
                "purchaseAprMinPercent": (
                    float(Decimal(product.purchase_apr_min_percent))
                    if product.purchase_apr_min_percent is not None
                    else None
                ),
                "purchaseAprMaxPercent": (
                    float(Decimal(product.purchase_apr_max_percent))
                    if product.purchase_apr_max_percent is not None
                    else None
                ),
                "introPurchaseAprPercent": (
                    float(Decimal(product.intro_purchase_apr_percent))
                    if product.intro_purchase_apr_percent is not None
                    else None
                ),
                "introPurchaseAprMonths": product.intro_purchase_apr_months,
                "balanceTransferAprPercent": (
                    float(Decimal(product.balance_transfer_apr_percent))
                    if product.balance_transfer_apr_percent is not None
                    else None
                ),
                "introBalanceTransferAprPercent": (
                    float(Decimal(product.intro_balance_transfer_apr_percent))
                    if product.intro_balance_transfer_apr_percent is not None
                    else None
                ),
                "introBalanceTransferMonths": product.intro_balance_transfer_months,
                "cashAdvanceAprPercent": (
                    float(Decimal(product.cash_advance_apr_percent))
                    if product.cash_advance_apr_percent is not None
                    else None
                ),
                "penaltyAprPercent": (
                    float(Decimal(product.penalty_apr_percent))
                    if product.penalty_apr_percent is not None
                    else None
                ),
                "gracePeriodDays": product.grace_period_days,
                "feeDetails": list(product.fee_details),
                "travelBenefits": list(product.travel_benefits),
                "protectionBenefits": list(product.protection_benefits),
                "creditLimitTerms": product.credit_limit_terms,
                "feeScheduleComplete": product.fee_schedule_complete,
                "interestTermsComplete": product.interest_terms_complete,
                "eligibleRevenueBands": [value.value for value in product.eligible_revenue_bands],
                "termsSummary": product.terms_summary,
                "tradeoffs": list(product.tradeoffs),
                "disclosures": list(product.disclosures),
                "active": product.active,
                "effectiveFrom": product.effective_from.astimezone(timezone.utc),
                "effectiveTo": (
                    product.effective_to.astimezone(timezone.utc)
                    if product.effective_to is not None
                    else None
                ),
                "catalogVersion": product.catalog_version,
                "termsVersion": product.terms_version,
                "sourceUrn": product.source_urn,
                "searchText": product.search_text,
                "searchVector": vector,
                "documentFingerprint": _product_fingerprint(product, embedding_deployment),
                "datasetVersion": dataset.manifest.dataset_version,
            }
        )
    return documents


def build_search_index(index_name: str = SEARCH_INDEX_NAME) -> SearchIndex:
    """Create the complete product-only Search index contract."""
    fields = [
        SimpleField(name="productId", type=SearchFieldDataType.String, key=True, filterable=True),
        SearchableField(name="name", type=SearchFieldDataType.String, sortable=True),
        SimpleField(
            name="category",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="cardTier",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="paymentType",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(name="segment", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="summary", type=SearchFieldDataType.String),
        SearchField(
            name="idealFor",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="features",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="spendCategories",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="controls",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="integrations",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="rewardType",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="rewardUnit",
            type=SearchFieldDataType.String,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="baseRewardRate",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SearchField(
            name="rewardDetails",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchableField(name="welcomeOfferSummary", type=SearchFieldDataType.String),
        SimpleField(
            name="welcomeBonusPoints",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="welcomeBonusValueAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="welcomeBonusSpendAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="welcomeBonusSpendMonths",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="annualFeeAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="additionalCardFeeAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="foreignTransactionFeePercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="balanceTransferFeePercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="cashAdvanceFeePercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="latePaymentFeeAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="returnedPaymentFeeAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="minimumInterestChargeAmount",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="purchaseAprMinPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="purchaseAprMaxPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="introPurchaseAprPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="introPurchaseAprMonths",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="balanceTransferAprPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="introBalanceTransferAprPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="introBalanceTransferMonths",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="cashAdvanceAprPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="penaltyAprPercent",
            type=SearchFieldDataType.Double,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="gracePeriodDays",
            type=SearchFieldDataType.Int32,
            filterable=True,
            sortable=True,
        ),
        SearchField(
            name="feeDetails",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="travelBenefits",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchField(
            name="protectionBenefits",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SearchableField(name="creditLimitTerms", type=SearchFieldDataType.String),
        SimpleField(
            name="feeScheduleComplete",
            type=SearchFieldDataType.Boolean,
            filterable=True,
        ),
        SimpleField(
            name="interestTermsComplete",
            type=SearchFieldDataType.Boolean,
            filterable=True,
        ),
        SimpleField(
            name="eligibleRevenueBands",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            filterable=True,
        ),
        SearchableField(name="termsSummary", type=SearchFieldDataType.String),
        SearchField(
            name="tradeoffs",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
            searchable=True,
            filterable=True,
            facetable=True,
        ),
        SimpleField(
            name="disclosures",
            type=SearchFieldDataType.Collection(SearchFieldDataType.String),
        ),
        SimpleField(name="active", type=SearchFieldDataType.Boolean, filterable=True),
        SimpleField(
            name="effectiveFrom",
            type=SearchFieldDataType.DateTimeOffset,
            filterable=True,
            sortable=True,
        ),
        SimpleField(
            name="effectiveTo",
            type=SearchFieldDataType.DateTimeOffset,
            filterable=True,
        ),
        SimpleField(
            name="catalogVersion",
            type=SearchFieldDataType.String,
            filterable=True,
        ),
        SimpleField(name="termsVersion", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="sourceUrn", type=SearchFieldDataType.String),
        SearchField(
            name="searchText",
            type=SearchFieldDataType.String,
            searchable=True,
            filterable=True,
            sortable=True,
            facetable=True,
            hidden=True,
        ),
        SearchField(
            name="searchVector",
            type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
            searchable=True,
            hidden=True,
            stored=False,
            vector_search_dimensions=EMBEDDING_DIMENSIONS,
            vector_search_profile_name=VECTOR_PROFILE_NAME,
        ),
        SimpleField(
            name="documentFingerprint",
            type=SearchFieldDataType.String,
            filterable=True,
        ),
        SimpleField(name="datasetVersion", type=SearchFieldDataType.String, filterable=True),
    ]
    vector_search = VectorSearch(
        algorithms=[
            HnswAlgorithmConfiguration(
                name=VECTOR_ALGORITHM_NAME,
                parameters=HnswParameters(metric=VectorSearchAlgorithmMetric.COSINE),
            )
        ],
        profiles=[
            VectorSearchProfile(
                name=VECTOR_PROFILE_NAME,
                algorithm_configuration_name=VECTOR_ALGORITHM_NAME,
            )
        ],
    )
    return SearchIndex(name=index_name, fields=fields, vector_search=vector_search)