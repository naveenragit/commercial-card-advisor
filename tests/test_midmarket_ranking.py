from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone

from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    CommercialCardAccountProfile,
    CommercialCardNeeds,
    ProductSearchCandidate,
    to_ranking_signals,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.ranking import rank_products


def _candidates() -> list[ProductSearchCandidate]:
    dataset = load_curated_dataset()
    retrieval = {
        "foundry_purchasing_control": 0.94,
        "vantage_virtual_pay": 0.88,
        "atlas_multi_entity_control": 0.72,
        "cedar_cashback": 0.65,
        "summit_corporate_rewards": 0.62,
        "working_capital_flex": 0.58,
        "horizon_business_travel": 0.45,
        "fleetway_commercial": 0.40,
    }
    return [
        ProductSearchCandidate(
            product_id=product.product_id,
            name=product.name,
            category=product.category,
            card_tier=product.card_tier,
            payment_type=product.payment_type,
            summary=product.summary,
            ideal_for=product.ideal_for,
            features=product.features,
            spend_categories=product.spend_categories,
            controls=product.controls,
            integrations=product.integrations,
            reward_type=product.reward_type,
            reward_unit=product.reward_unit,
            base_reward_rate=product.base_reward_rate,
            reward_details=product.reward_details,
            welcome_offer_summary=product.welcome_offer_summary,
            welcome_bonus_value_amount=product.welcome_bonus_value_amount,
            annual_fee_amount=product.annual_fee_amount,
            additional_card_fee_amount=product.additional_card_fee_amount,
            foreign_transaction_fee_percent=product.foreign_transaction_fee_percent,
            purchase_apr_min_percent=product.purchase_apr_min_percent,
            purchase_apr_max_percent=product.purchase_apr_max_percent,
            intro_purchase_apr_percent=product.intro_purchase_apr_percent,
            intro_purchase_apr_months=product.intro_purchase_apr_months,
            fee_details=product.fee_details,
            travel_benefits=product.travel_benefits,
            protection_benefits=product.protection_benefits,
            terms_summary=product.terms_summary,
            tradeoffs=product.tradeoffs,
            disclosures=product.disclosures,
            catalog_version=product.catalog_version,
            terms_version=product.terms_version,
            terms_as_of=product.effective_from.date(),
            source_urn=product.source_urn,
            retrieval_score=retrieval[product.product_id],
        )
        for product in dataset.products
        if product.product_id in retrieval
    ]


def _needs() -> CommercialCardNeeds:
    return CommercialCardNeeds(
        primary_goals=["procurement", "controls", "virtual_cards"],
        spend_categories=["procurement", "software"],
        required_controls=["vendor allowlist", "single use"],
        required_integrations=["erp export"],
        fee_sensitivity="medium",
        reward_preference="none",
    )


def _rank(account: CommercialCardAccountProfile):
    return rank_products(
        recommendation_id="recommendation_demo",
        tenant_id=account.tenant_id,
        subject_id=account.subject_id,
        session_id="session_demo",
        account_id=account.account_id,
        needs=_needs(),
        signals=to_ranking_signals(account),
        candidates=_candidates(),
        created_at=datetime(2026, 7, 11, tzinfo=timezone.utc),
    )


def test_fixed_fixtures_produce_stable_explainable_top_three() -> None:
    account = load_curated_dataset().accounts[0]
    recommendation = _rank(account)

    assert [item.product_id for item in recommendation.items] == [
        "vantage_virtual_pay",
        "foundry_purchasing_control",
        "atlas_multi_entity_control",
    ]
    assert all(len(item.reasons) >= 2 and item.tradeoff for item in recommendation.items)
    assert all(0 <= item.total_score <= 1 for item in recommendation.items)
    assert all("searchText" not in item.model_dump_json() for item in recommendation.items)


def test_prohibited_account_counterfactuals_cannot_change_ranking() -> None:
    baseline = load_curated_dataset().accounts[0]
    changed = baseline.model_dump(mode="json", by_alias=True)
    changed.update(
        {
            "companyName": "Different Clearly Synthetic Company",
            "industry": "Different synthetic industry",
            "headquartersRegion": "Different Test Region",
            "annualRevenueBand": "100m_250m",
            "relationshipStatus": "strategic",
            "delinquencyStatus": "past_due",
            "aggregateCreditLimit": {"amount": "900000.00", "currency": "USD"},
            "aggregateCurrentBalance": {"amount": "100000.00", "currency": "USD"},
            "aggregateAvailableCredit": {"amount": "800000.00", "currency": "USD"},
            "serviceNotes": ["Different private synthetic note"],
        }
    )
    changed_account = CommercialCardAccountProfile.model_validate(changed)

    first = _rank(baseline)
    second = _rank(changed_account)
    assert first.items == second.items
    assert first.query_fingerprint == second.query_fingerprint
    assert first.status == second.status


def test_cross_border_fee_need_favors_zero_foreign_transaction_fee() -> None:
    account = load_curated_dataset().accounts[2]
    needs = CommercialCardNeeds(
        primary_goals=["travel"],
        spend_categories=["travel"],
        international_travel=True,
        cross_border_spend=True,
        fee_sensitivity="high",
        reward_preference="travel",
    )

    recommendation = rank_products(
        recommendation_id="recommendation_cross_border",
        tenant_id=account.tenant_id,
        subject_id=account.subject_id,
        session_id="session_cross_border",
        account_id=account.account_id,
        needs=needs,
        signals=to_ranking_signals(account),
        candidates=_candidates(),
        created_at=datetime(2026, 7, 11, tzinfo=timezone.utc),
    )

    assert recommendation.items[0].product_id == "horizon_business_travel"
    assert recommendation.items[0].score_breakdown.cost_fit == 0.5