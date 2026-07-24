"""Strict versioned contracts for synthetic commercial-card data and APIs."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    field_validator,
    model_validator,
)

BoundedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Identifier = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^[a-z0-9][a-z0-9_-]{2,127}$"),
]
DecimalString = Annotated[
    Decimal,
    PlainSerializer(lambda value: format(value, "f"), return_type=str, when_used="json"),
]
CardLastFour = Annotated[str, StringConstraints(pattern=r"^\d{4}$")]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


def _to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class ContractModel(BaseModel):
    """Base for strict camel-case wire contracts."""

    model_config = ConfigDict(
        alias_generator=_to_camel,
        extra="forbid",
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class VersionedContract(ContractModel):
    """Runtime contract with one supported schema major."""

    schema_version: Literal[1] = 1


class Money(ContractModel):
    """Currency amount serialized as an exact decimal string."""

    amount: DecimalString = Field(max_digits=18, decimal_places=2)
    currency: Literal["USD"] = "USD"

    @field_validator("amount")
    @classmethod
    def validate_money_scale(cls, value: Decimal) -> Decimal:
        if value < 0:
            raise ValueError("Money amount cannot be negative")
        if value.as_tuple().exponent < -2:
            raise ValueError("Money amount supports at most two decimal places")
        return value.quantize(Decimal("0.01"))


class Goal(StrEnum):
    REWARDS = "rewards"
    WORKING_CAPITAL = "working_capital"
    CONTROLS = "controls"
    TRAVEL = "travel"
    DINING = "dining"
    FLEET = "fleet"
    PROCUREMENT = "procurement"
    VIRTUAL_CARDS = "virtual_cards"


class SpendCategory(StrEnum):
    TRAVEL = "travel"
    DINING = "dining"
    FUEL = "fuel"
    MAINTENANCE = "maintenance"
    PROCUREMENT = "procurement"
    SOFTWARE = "software"
    INVENTORY = "inventory"
    HEALTHCARE = "healthcare"
    OTHER = "other"


class RevenueBand(StrEnum):
    MM_10_25 = "10m_25m"
    MM_25_50 = "25m_50m"
    MM_50_100 = "50m_100m"
    MM_100_250 = "100m_250m"


class EmployeeBand(StrEnum):
    E_50_99 = "50_99"
    E_100_249 = "100_249"
    E_250_499 = "250_499"
    E_500_999 = "500_999"


class CardholderBand(StrEnum):
    C_1_24 = "1_24"
    C_25_49 = "25_49"
    C_50_99 = "50_99"
    C_100_249 = "100_249"
    C_250_PLUS = "250_plus"


class NeedProfile(ContractModel):
    """Operational need flags safe for ranking and explanation."""

    travel: bool = False
    vendor_controls: bool = False
    fleet: bool = False
    virtual_cards: bool = False


class SyntheticCustomer(ContractModel):
    """Fictional caller identity displayed only within the demo account."""

    customer_id: Identifier
    full_name: ShortText
    role: ShortText


class CurrentCardSnapshot(ContractModel):
    """Account-owned snapshot of the caller's current fictional card terms.

    Carries the full comparable detail set so the caller's existing card can be
    placed side-by-side against any catalog product, even when the current card
    (for example the legacy commercial card) is not part of the marketed catalog.
    """

    product_id: Identifier
    product_name: ShortText
    card_last_four: CardLastFour
    card_tier: Literal["standard", "premium", "platinum", "specialty"]
    payment_type: Literal["pay_in_full", "revolving", "flexible"]
    opened_on: date
    summary: BoundedText
    features: list[ShortText] = Field(min_length=1, max_length=20)
    spend_categories: list[SpendCategory] = Field(default_factory=list, max_length=12)
    controls: list[ShortText] = Field(default_factory=list, max_length=20)
    integrations: list[ShortText] = Field(default_factory=list, max_length=20)
    reward_type: Literal["points", "cashback", "travel", "none"]
    reward_unit: Literal["points_per_usd", "miles_per_usd", "percent_cashback", "none"]
    base_reward_rate: DecimalString = Field(ge=0, le=100, max_digits=6, decimal_places=2)
    reward_summary: BoundedText
    reward_details: list[BoundedText] = Field(min_length=1, max_length=12)
    welcome_offer_summary: BoundedText
    welcome_bonus_points: int = Field(ge=0, le=1_000_000)
    welcome_bonus_value_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    welcome_bonus_spend_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    welcome_bonus_spend_months: int = Field(ge=0, le=24)
    annual_fee_amount: Money
    additional_card_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    foreign_transaction_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    balance_transfer_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    cash_advance_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    late_payment_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    returned_payment_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    minimum_interest_charge_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    purchase_apr_min_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    purchase_apr_max_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_purchase_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_purchase_apr_months: int = Field(default=0, ge=0, le=36)
    balance_transfer_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_balance_transfer_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_balance_transfer_months: int = Field(default=0, ge=0, le=36)
    cash_advance_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    penalty_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    grace_period_days: int = Field(default=0, ge=0, le=90)
    fee_terms: list[BoundedText] = Field(min_length=1, max_length=12)
    travel_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    protection_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    credit_limit_terms: BoundedText
    terms_summary: BoundedText
    tradeoffs: list[BoundedText] = Field(min_length=1, max_length=8)
    disclosures: list[BoundedText] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_current_card_terms(self) -> CurrentCardSnapshot:
        if self.payment_type != "pay_in_full":
            if self.purchase_apr_min_percent is None or self.purchase_apr_max_percent is None:
                raise ValueError("Revolving current cards require a purchase APR range")
            if self.purchase_apr_min_percent > self.purchase_apr_max_percent:
                raise ValueError("Current card purchase APR minimum cannot exceed its maximum")
        if (self.intro_purchase_apr_percent is None) != (self.intro_purchase_apr_months == 0):
            raise ValueError("Introductory purchase APR and duration must be specified together")
        if (self.intro_balance_transfer_apr_percent is None) != (
            self.intro_balance_transfer_months == 0
        ):
            raise ValueError("Introductory transfer APR and duration must be specified together")
        if self.reward_type == "none":
            if self.reward_unit != "none" or self.base_reward_rate != 0:
                raise ValueError(
                    "Current cards without rewards must use a zero, unitless reward rate"
                )
        elif self.reward_unit == "none":
            raise ValueError("Reward-earning current cards require a reward unit")
        return self


class CommercialCardTransaction(ContractModel):
    """Bounded recent activity used to ground fee and spend discussions."""

    transaction_id: Identifier
    posted_at: datetime
    merchant_name: ShortText
    amount: Money
    category: SpendCategory
    transaction_type: Literal["purchase", "cash_advance"] = "purchase"
    card_last_four: CardLastFour
    merchant_city: ShortText
    merchant_country: ShortText
    original_amount: DecimalString | None = Field(
        default=None,
        ge=0,
        max_digits=18,
        decimal_places=2,
    )
    original_currency: CurrencyCode | None = None
    status: Literal["posted", "pending"] = "posted"

    @model_validator(mode="after")
    def validate_original_currency_pair(self) -> CommercialCardTransaction:
        if (self.original_amount is None) != (self.original_currency is None):
            raise ValueError("Original amount and currency must be provided together")
        if self.original_currency == "USD":
            raise ValueError("Original currency is reserved for non-USD transactions")
        return self


class FeeType(StrEnum):
    ADDITIONAL_CARD = "additional_card"
    ANNUAL_PROGRAM = "annual_program"
    CASH_ADVANCE = "cash_advance"
    FOREIGN_TRANSACTION = "foreign_transaction"
    LATE_PAYMENT = "late_payment"
    RETURNED_PAYMENT = "returned_payment"


class CommercialCardFeeAssessment(ContractModel):
    """Posted fee evidence tied to the current account and optional transaction."""

    fee_id: Identifier
    fee_type: FeeType
    assessed_at: datetime
    amount: Money
    card_last_four: CardLastFour
    related_transaction_id: Identifier | None = None
    basis_amount: Money | None = None
    rate_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    explanation: BoundedText
    status: Literal["posted", "credited"] = "posted"


class SessionFeeCredit(VersionedContract):
    """Session-owned synthetic credit for one assessed fee."""

    tenant_id: Identifier
    subject_id: Identifier
    session_id: Identifier
    account_id: Identifier
    fee_id: Identifier
    fee_type: FeeType
    amount: Money
    credited_at: datetime


class CommercialCardAccountProfile(VersionedContract):
    """Owner-bound synthetic account aggregate stored only in MongoDB."""

    tenant_id: Identifier
    subject_id: Identifier
    account_id: Identifier
    company_id: Identifier
    company_name: ShortText
    synthetic: Literal[True]
    industry: ShortText
    headquarters_region: ShortText
    annual_revenue_band: RevenueBand
    employee_count_band: EmployeeBand
    years_in_business_band: Literal["2_4", "5_9", "10_19", "20_plus"]
    relationship_status: Literal["new", "established", "strategic"]
    account_status: Literal["active", "restricted"]
    delinquency_status: Literal["current", "past_due"]
    aggregate_credit_limit: Money
    aggregate_current_balance: Money
    aggregate_available_credit: Money
    cardholder_count: int = Field(ge=1, le=10000)
    active_card_count: int = Field(ge=1, le=10000)
    current_products: list[Identifier] = Field(max_length=20)
    customer: SyntheticCustomer
    current_cards: list[CurrentCardSnapshot] = Field(min_length=1, max_length=20)
    recent_transactions: list[CommercialCardTransaction] = Field(min_length=1, max_length=20)
    fee_assessments: list[CommercialCardFeeAssessment] = Field(min_length=1, max_length=12)
    trailing_twelve_month_spend: Money
    spend_by_category: dict[SpendCategory, DecimalString] = Field(min_length=1, max_length=12)
    need_profile: NeedProfile
    requested_cardholder_band: CardholderBand
    requested_capabilities: list[ShortText] = Field(max_length=20)
    current_capability_gaps: list[ShortText] = Field(max_length=20)
    current_pain_points: list[BoundedText] = Field(max_length=12)
    service_notes: list[BoundedText] = Field(default_factory=list, max_length=12)
    review_date: date
    as_of: datetime
    source_version: ShortText

    @model_validator(mode="after")
    def validate_reconciliation(self) -> CommercialCardAccountProfile:
        amounts = (
            self.aggregate_credit_limit,
            self.aggregate_current_balance,
            self.aggregate_available_credit,
            self.trailing_twelve_month_spend,
        )
        if len({money.currency for money in amounts}) != 1:
            raise ValueError("Account money currencies must match")
        if (
            self.aggregate_current_balance.amount + self.aggregate_available_credit.amount
            != self.aggregate_credit_limit.amount
        ):
            raise ValueError("Account balance and available credit must reconcile to the limit")
        category_total = sum(self.spend_by_category.values(), Decimal("0"))
        if abs(category_total - Decimal("100")) > Decimal("0.01"):
            raise ValueError("Spend category percentages must total 100")
        if self.active_card_count > self.cardholder_count:
            raise ValueError("Active card count cannot exceed cardholders")
        if {card.product_id for card in self.current_cards} != set(self.current_products):
            raise ValueError("Current card snapshots must match current product identifiers")
        card_last_four = {card.card_last_four for card in self.current_cards}
        if len(card_last_four) != len(self.current_cards):
            raise ValueError("Current card last-four values must be unique")
        transaction_ids = [item.transaction_id for item in self.recent_transactions]
        if len(transaction_ids) != len(set(transaction_ids)):
            raise ValueError("Recent transaction identifiers must be unique")
        transaction_by_id = {item.transaction_id: item for item in self.recent_transactions}
        fee_ids = [item.fee_id for item in self.fee_assessments]
        if len(fee_ids) != len(set(fee_ids)):
            raise ValueError("Fee assessment identifiers must be unique")
        for item in [*self.recent_transactions, *self.fee_assessments]:
            if item.card_last_four not in card_last_four:
                raise ValueError("Account activity must reference a current card")
            activity_at = getattr(item, "posted_at", getattr(item, "assessed_at", None))
            if activity_at is None or activity_at.tzinfo is None:
                raise ValueError("Account activity timestamps must include a timezone")
            if activity_at > self.as_of:
                raise ValueError("Account activity cannot be later than the account snapshot")
        for fee in self.fee_assessments:
            if (
                fee.related_transaction_id is not None
                and fee.related_transaction_id not in transaction_by_id
            ):
                raise ValueError("Fee assessment references an unknown transaction")
            if fee.fee_type == FeeType.FOREIGN_TRANSACTION:
                if (
                    fee.related_transaction_id is None
                    or fee.basis_amount is None
                    or fee.rate_percent is None
                ):
                    raise ValueError("Foreign transaction fees require linked basis and rate")
                related = transaction_by_id[fee.related_transaction_id]
                if related.original_currency is None:
                    raise ValueError("Foreign transaction fees must link to non-USD activity")
        return self


class NeedEvidence(ContractModel):
    """Short transcript-derived evidence bound to one turn."""

    turn_id: Identifier
    statement: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=240),
    ]


class CommercialCardNeeds(VersionedContract):
    """Validated structured conversation input accepted by retrieval and ranking."""

    primary_goals: list[Goal] = Field(min_length=1, max_length=7)
    monthly_spend_estimate: Money | None = None
    spend_categories: list[SpendCategory] = Field(default_factory=list, max_length=12)
    employee_cardholder_estimate: int | None = Field(default=None, ge=1, le=10000)
    international_travel: bool | None = None
    cross_border_spend: bool | None = None
    required_controls: list[ShortText] = Field(default_factory=list, max_length=20)
    required_integrations: list[ShortText] = Field(default_factory=list, max_length=20)
    payment_preference: Literal["pay_in_full", "flexible", "unknown"] = "unknown"
    fee_sensitivity: Literal["low", "medium", "high", "unknown"] = "unknown"
    reward_preference: Literal["points", "cashback", "travel", "none", "unknown"] = "unknown"
    intro_offer_preference: Literal["important", "not_important", "unknown"] = "unknown"
    explicit_product_ids: list[Identifier] = Field(default_factory=list, max_length=8)
    excluded_product_ids: list[Identifier] = Field(default_factory=list, max_length=8)
    unknown_fields: list[ShortText] = Field(default_factory=list, max_length=20)
    evidence: list[NeedEvidence] = Field(default_factory=list, max_length=20)


class CommercialCardProduct(VersionedContract):
    """Fictional product-only search source and model-visible catalog contract."""

    product_id: Identifier
    name: ShortText
    fictional: Literal[True]
    category: Literal[
        "rewards",
        "travel",
        "purchasing",
        "fleet",
        "virtual_cards",
        "cashback",
        "working_capital",
        "multi_entity_controls",
    ]
    card_tier: Literal["standard", "premium", "platinum", "specialty"]
    payment_type: Literal["pay_in_full", "revolving", "flexible"]
    segment: Literal["midmarket"] = "midmarket"
    summary: BoundedText
    ideal_for: list[ShortText] = Field(min_length=1, max_length=12)
    features: list[ShortText] = Field(min_length=1, max_length=20)
    spend_categories: list[SpendCategory] = Field(default_factory=list, max_length=12)
    controls: list[ShortText] = Field(default_factory=list, max_length=20)
    integrations: list[ShortText] = Field(default_factory=list, max_length=20)
    reward_type: Literal["points", "cashback", "travel", "none"]
    reward_unit: Literal["points_per_usd", "miles_per_usd", "percent_cashback", "none"]
    base_reward_rate: DecimalString = Field(ge=0, le=100, max_digits=6, decimal_places=2)
    reward_details: list[BoundedText] = Field(min_length=1, max_length=12)
    welcome_offer_summary: BoundedText
    welcome_bonus_points: int = Field(ge=0, le=1_000_000)
    welcome_bonus_value_amount: DecimalString = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    welcome_bonus_spend_amount: DecimalString = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    welcome_bonus_spend_months: int = Field(ge=0, le=24)
    annual_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    additional_card_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    foreign_transaction_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    balance_transfer_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    cash_advance_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    late_payment_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    returned_payment_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    minimum_interest_charge_amount: DecimalString = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    purchase_apr_min_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    purchase_apr_max_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_purchase_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_purchase_apr_months: int = Field(ge=0, le=36)
    balance_transfer_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_balance_transfer_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    intro_balance_transfer_months: int = Field(ge=0, le=36)
    cash_advance_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    penalty_apr_percent: DecimalString | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    grace_period_days: int = Field(ge=0, le=90)
    fee_details: list[BoundedText] = Field(min_length=1, max_length=12)
    travel_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    protection_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    credit_limit_terms: BoundedText
    fee_schedule_complete: Literal[True]
    interest_terms_complete: Literal[True]
    eligible_revenue_bands: list[RevenueBand] = Field(default_factory=list, max_length=8)
    terms_summary: BoundedText
    tradeoffs: list[BoundedText] = Field(min_length=1, max_length=8)
    disclosures: list[BoundedText] = Field(min_length=1, max_length=8)
    active: bool
    effective_from: datetime
    effective_to: datetime | None = None
    catalog_version: ShortText
    terms_version: ShortText
    source_urn: Annotated[
        str,
        StringConstraints(pattern=r"^urn:midmarket-cards:catalog:[a-z0-9:_-]{3,160}$"),
    ]
    search_text: Annotated[str, StringConstraints(min_length=1, max_length=2000)]

    @model_validator(mode="after")
    def validate_product_dates(self) -> CommercialCardProduct:
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("Product effectiveTo must follow effectiveFrom")
        if self.payment_type != "pay_in_full":
            if self.purchase_apr_min_percent is None or self.purchase_apr_max_percent is None:
                raise ValueError("Revolving products require a purchase APR range")
            if self.purchase_apr_min_percent > self.purchase_apr_max_percent:
                raise ValueError("Product purchase APR minimum cannot exceed its maximum")
        if (self.intro_purchase_apr_percent is None) != (self.intro_purchase_apr_months == 0):
            raise ValueError("Introductory purchase APR and duration must be specified together")
        if (self.intro_balance_transfer_apr_percent is None) != (
            self.intro_balance_transfer_months == 0
        ):
            raise ValueError("Introductory transfer APR and duration must be specified together")
        if self.reward_type == "none":
            if self.reward_unit != "none" or self.base_reward_rate != 0:
                raise ValueError("Products without rewards must use a zero, unitless reward rate")
        elif self.reward_unit == "none":
            raise ValueError("Reward products require a reward unit")
        return self

    @field_validator("name", "summary", "terms_summary", "search_text")
    @classmethod
    def reject_contact_or_production_markers(cls, value: str) -> str:
        prohibited = ("production export", "customer export", "@", "http://", "https://")
        if any(marker in value.casefold() for marker in prohibited):
            raise ValueError("Product text contains a prohibited source or contact marker")
        if re.search(r"\+?1?[ .-]?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}", value):
            raise ValueError("Product text contains a realistic phone number")
        return value


class ProductSearchCandidate(ContractModel):
    """Typed, model-safe Search projection with no raw text, vector, or response payload."""

    product_id: Identifier
    name: ShortText
    category: Literal[
        "rewards",
        "travel",
        "purchasing",
        "fleet",
        "virtual_cards",
        "cashback",
        "working_capital",
        "multi_entity_controls",
    ]
    card_tier: Literal["standard", "premium", "platinum", "specialty"]
    payment_type: Literal["pay_in_full", "revolving", "flexible"]
    summary: BoundedText
    ideal_for: list[ShortText] = Field(min_length=1, max_length=12)
    features: list[ShortText] = Field(min_length=1, max_length=20)
    spend_categories: list[SpendCategory] = Field(default_factory=list, max_length=12)
    controls: list[ShortText] = Field(default_factory=list, max_length=20)
    integrations: list[ShortText] = Field(default_factory=list, max_length=20)
    reward_type: Literal["points", "cashback", "travel", "none"]
    reward_unit: Literal["points_per_usd", "miles_per_usd", "percent_cashback", "none"]
    base_reward_rate: DecimalString = Field(ge=0, le=100, max_digits=6, decimal_places=2)
    reward_details: list[BoundedText] = Field(min_length=1, max_length=12)
    welcome_offer_summary: BoundedText
    welcome_bonus_value_amount: DecimalString = Field(
        ge=0,
        max_digits=10,
        decimal_places=2,
    )
    annual_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    additional_card_fee_amount: DecimalString = Field(ge=0, max_digits=10, decimal_places=2)
    foreign_transaction_fee_percent: DecimalString = Field(
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2,
    )
    purchase_apr_min_percent: DecimalString | None = Field(default=None, ge=0, le=100)
    purchase_apr_max_percent: DecimalString | None = Field(default=None, ge=0, le=100)
    intro_purchase_apr_percent: DecimalString | None = Field(default=None, ge=0, le=100)
    intro_purchase_apr_months: int = Field(ge=0, le=36)
    fee_details: list[BoundedText] = Field(min_length=1, max_length=12)
    travel_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    protection_benefits: list[BoundedText] = Field(default_factory=list, max_length=12)
    terms_summary: BoundedText
    tradeoffs: list[BoundedText] = Field(min_length=1, max_length=8)
    disclosures: list[BoundedText] = Field(min_length=1, max_length=8)
    catalog_version: ShortText
    terms_version: ShortText
    terms_as_of: date
    source_urn: Annotated[
        str,
        StringConstraints(pattern=r"^urn:midmarket-cards:catalog:[a-z0-9:_-]{3,160}$"),
    ]
    retrieval_score: float = Field(ge=0, le=1)


class AccountRankingSignals(ContractModel):
    """Only account-derived fields permitted to influence POC ranking."""

    spend_by_category: dict[SpendCategory, DecimalString]
    need_profile: NeedProfile
    requested_cardholder_band: CardholderBand
    current_capability_gaps: list[ShortText]


def to_ranking_signals(account: CommercialCardAccountProfile) -> AccountRankingSignals:
    """Project an account into the field-level ranking allowlist."""
    return AccountRankingSignals(
        spend_by_category=account.spend_by_category,
        need_profile=account.need_profile,
        requested_cardholder_band=account.requested_cardholder_band,
        current_capability_gaps=account.current_capability_gaps,
    )


class ScoreBreakdown(ContractModel):
    retrieval: float = Field(ge=0, le=1)
    preference_fit: float = Field(ge=0, le=1)
    capability_coverage: float = Field(ge=0, le=1)
    cost_fit: float = Field(ge=0, le=1)
    operational_fit: float = Field(ge=0, le=1)


class RecommendationItem(ContractModel):
    product_id: Identifier
    product_name: ShortText
    product_summary: BoundedText
    total_score: float = Field(ge=0, le=1)
    score_breakdown: ScoreBreakdown
    matched_needs: list[ShortText] = Field(default_factory=list, max_length=20)
    matched_profile_signals: list[ShortText] = Field(default_factory=list, max_length=20)
    search_evidence: list[ShortText] = Field(default_factory=list, max_length=12)
    reasons: list[BoundedText] = Field(min_length=2, max_length=4)
    tradeoff: BoundedText
    unmet_needs: list[ShortText] = Field(default_factory=list, max_length=20)
    confidence: Literal["high", "medium", "low", "insufficient_information"]
    terms_version: ShortText
    terms_as_of: date


class RecommendationSet(VersionedContract):
    recommendation_id: Identifier
    tenant_id: Identifier
    subject_id: Identifier
    session_id: Identifier
    account_id: Identifier
    catalog_version: ShortText
    query_fingerprint: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    created_at: datetime
    status: Literal["complete", "partial", "insufficient_information"]
    items: list[RecommendationItem] = Field(max_length=3)


class ProjectionContract(VersionedContract):
    """Display-safe retained event shared by Python and the isolated frontend."""

    version: Literal[1] = 1
    event_id: Identifier
    session_id: Identifier
    agent_instance_id: Identifier
    turn_id: Identifier | None = None
    sequence: int = Field(ge=1)
    timestamp: int = Field(ge=0)
    type: Literal[
        "RUN_STARTED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",
        "TOOL_CALL_START",
        "TOOL_CALL_ARGS",
        "TOOL_CALL_END",
        "TOOL_CALL_RESULT",
        "STATE_DELTA",
        "CUSTOM",
        "RUN_FINISHED",
        "RUN_ERROR",
    ]
    payload: dict[str, Any]

    @model_validator(mode="after")
    def validate_event_payload(self) -> ProjectionContract:
        from ..projection import ProjectionEventType, validate_projection_payload

        validate_projection_payload(ProjectionEventType(self.type), self.payload)
        return self


class ConsentEvent(VersionedContract):
    consent_event_id: Identifier
    tenant_id: Identifier
    subject_id: Identifier
    session_id: Identifier
    account_id: Identifier
    recommendation_id: Identifier
    product_ids: list[Identifier] = Field(min_length=1, max_length=3)
    actor: Literal["customer"]
    channel: Literal["voice", "ui"]
    consent_text: BoundedText
    disclosure_versions: list[ShortText] = Field(min_length=1, max_length=8)
    consented_at: datetime
    expires_at: datetime
    used_at: datetime | None = None

    @model_validator(mode="after")
    def validate_consent_window(self) -> ConsentEvent:
        if self.expires_at <= self.consented_at:
            raise ValueError("Consent expiry must follow consent time")
        return self


class ReferralRecord(VersionedContract):
    referral_id: Identifier
    tenant_id: Identifier
    subject_id: Identifier
    company_id: Identifier
    account_id: Identifier
    session_id: Identifier
    recommendation_id: Identifier
    selected_product_ids: list[Identifier] = Field(min_length=1, max_length=3)
    customer_goals: list[Goal] = Field(min_length=1, max_length=7)
    consent_event_id: Identifier
    consent_channel: Literal["voice", "ui"]
    consent_text: BoundedText
    consented_at: datetime
    disclosure_versions: list[ShortText] = Field(min_length=1, max_length=8)
    preferred_follow_up_channel: Literal["secure_message", "relationship_manager"]
    status: Literal["requested", "acknowledged", "cancelled"]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime

    @model_validator(mode="after")
    def validate_referral_timestamps(self) -> ReferralRecord:
        for value in (self.consented_at, self.created_at, self.updated_at, self.expires_at):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Referral timestamps must be timezone-aware")
        if (
            self.consented_at > self.created_at
            or self.updated_at < self.created_at
            or self.expires_at <= self.created_at
        ):
            raise ValueError("Referral timestamps are inconsistent")
        return self


class ReferralRequest(ContractModel):
    """Customer-selected referral payload bound to trusted execution context."""

    recommendation_id: Identifier
    selected_product_ids: list[Identifier] = Field(min_length=1, max_length=3)
    customer_goals: list[Goal] = Field(min_length=1, max_length=7)
    consent_event_id: Identifier
    disclosure_versions: list[ShortText] = Field(min_length=1, max_length=8)
    preferred_follow_up_channel: Literal["secure_message", "relationship_manager"]

    @field_validator("selected_product_ids", "disclosure_versions")
    @classmethod
    def require_unique_values(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("Referral values must be unique")
        return values


UTC = UTC


__all__ = [
    "AccountRankingSignals",
    "CardholderBand",
    "CommercialCardAccountProfile",
    "CommercialCardFeeAssessment",
    "CommercialCardNeeds",
    "CommercialCardProduct",
    "CommercialCardTransaction",
    "ConsentEvent",
    "CurrentCardSnapshot",
    "FeeType",
    "Goal",
    "Money",
    "NeedProfile",
    "ProjectionContract",
    "ProductSearchCandidate",
    "RecommendationItem",
    "RecommendationSet",
    "ReferralRecord",
    "ReferralRequest",
    "RevenueBand",
    "ScoreBreakdown",
    "SessionFeeCredit",
    "SpendCategory",
    "SyntheticCustomer",
    "to_ranking_signals",
]
