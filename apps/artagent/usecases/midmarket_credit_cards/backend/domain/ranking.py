"""Deterministic commercial-card ranking over explicitly allowed inputs."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal

from .models import (
    AccountRankingSignals,
    CommercialCardNeeds,
    Goal,
    ProductSearchCandidate,
    RecommendationItem,
    RecommendationSet,
    ScoreBreakdown,
)

_GOAL_CATEGORIES = {
    Goal.REWARDS: {"rewards", "cashback"},
    Goal.WORKING_CAPITAL: {"working_capital"},
    Goal.CONTROLS: {"purchasing", "virtual_cards", "multi_entity_controls", "fleet"},
    Goal.TRAVEL: {"travel"},
    Goal.DINING: {"rewards", "cashback", "travel"},
    Goal.FLEET: {"fleet"},
    Goal.PROCUREMENT: {"purchasing", "virtual_cards", "multi_entity_controls"},
    Goal.VIRTUAL_CARDS: {"virtual_cards"},
}
_PROFILE_SIGNALS = {
    "travel": ("travel",),
    "vendor controls": ("vendor", "purchasing", "procurement"),
    "fleet": ("fleet", "fuel", "maintenance", "driver"),
    "virtual cards": ("virtual", "single use", "supplier"),
}
_WEIGHTS = {
    "retrieval": Decimal("0.35"),
    "preference_fit": Decimal("0.25"),
    "capability_coverage": Decimal("0.20"),
    "cost_fit": Decimal("0.10"),
    "operational_fit": Decimal("0.10"),
}


def _normalize(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


def _matches(requirement: str, catalog_values: list[str]) -> bool:
    normalized = _normalize(requirement)
    required_tokens = set(normalized.split())
    for value in catalog_values:
        candidate = _normalize(value)
        if normalized in candidate or candidate in normalized:
            return True
        if required_tokens and required_tokens <= set(candidate.split()):
            return True
    return False


def _mean(values: list[float], *, default: float) -> float:
    return sum(values) / len(values) if values else default


def _preference_fit(needs: CommercialCardNeeds, product: ProductSearchCandidate) -> float:
    checks: list[float] = []
    checks.extend(
        float(product.category in _GOAL_CATEGORIES[goal]) for goal in needs.primary_goals
    )
    checks.extend(
        float(category in product.spend_categories) for category in needs.spend_categories
    )
    if needs.reward_preference != "unknown":
        checks.append(float(product.reward_type == needs.reward_preference))
    if needs.payment_preference == "flexible":
        checks.append(float(product.category == "working_capital"))
    elif needs.payment_preference == "pay_in_full":
        checks.append(float(product.category != "working_capital"))
    if needs.explicit_product_ids:
        checks.append(float(product.product_id in needs.explicit_product_ids))
    return _mean(checks, default=0.5)


def _capability_coverage(
    needs: CommercialCardNeeds,
    product: ProductSearchCandidate,
) -> tuple[float, list[str], list[str]]:
    requirements = [*needs.required_controls, *needs.required_integrations]
    catalog_values = [*product.features, *product.controls, *product.integrations]
    matched = [requirement for requirement in requirements if _matches(requirement, catalog_values)]
    unmet = [requirement for requirement in requirements if requirement not in matched]
    score = len(matched) / len(requirements) if requirements else 1.0
    return score, matched, unmet


def _cost_fit(needs: CommercialCardNeeds, product: ProductSearchCandidate) -> float:
    fee = float(product.annual_fee_amount)
    if needs.fee_sensitivity == "high":
        annual_fee_fit = max(0.0, 1.0 - fee / 250.0)
    elif needs.fee_sensitivity == "medium":
        annual_fee_fit = max(0.25, 1.0 - fee / 500.0)
    elif needs.fee_sensitivity == "low":
        annual_fee_fit = 1.0
    else:
        annual_fee_fit = 0.5
    if (
        needs.fee_sensitivity in {"high", "medium"}
        and (needs.cross_border_spend is True or needs.international_travel is True)
    ):
        foreign_fee_fit = max(
            0.0,
            1.0 - float(product.foreign_transaction_fee_percent) / 3.0,
        )
        return _mean([annual_fee_fit, foreign_fee_fit], default=0.5)
    return annual_fee_fit


def _operational_fit(
    needs: CommercialCardNeeds,
    signals: AccountRankingSignals,
    product: ProductSearchCandidate,
) -> tuple[float, list[str]]:
    catalog_values = [
        product.category,
        *product.ideal_for,
        *product.features,
        *product.controls,
        *product.integrations,
    ]
    checks: list[float] = []
    matched: list[str] = []
    for label, active in (
        ("travel", signals.need_profile.travel),
        ("vendor controls", signals.need_profile.vendor_controls),
        ("fleet", signals.need_profile.fleet),
        ("virtual cards", signals.need_profile.virtual_cards),
    ):
        if active:
            is_match = any(_matches(keyword, catalog_values) for keyword in _PROFILE_SIGNALS[label])
            checks.append(float(is_match))
            if is_match:
                matched.append(label)
    for gap in signals.current_capability_gaps:
        is_match = _matches(gap, catalog_values)
        checks.append(float(is_match))
        if is_match:
            matched.append(gap)
    if needs.employee_cardholder_estimate is not None:
        checks.append(float(_matches("employee card", catalog_values)))
        if checks[-1]:
            matched.append("employee card support")
    return _mean(checks, default=0.5), matched


def _score(
    needs: CommercialCardNeeds,
    signals: AccountRankingSignals,
    product: ProductSearchCandidate,
) -> tuple[float, ScoreBreakdown, list[str], list[str], list[str]]:
    capability, matched_requirements, unmet = _capability_coverage(needs, product)
    operational, profile_matches = _operational_fit(needs, signals, product)
    components = ScoreBreakdown(
        retrieval=round(product.retrieval_score, 6),
        preference_fit=round(_preference_fit(needs, product), 6),
        capability_coverage=round(capability, 6),
        cost_fit=round(_cost_fit(needs, product), 6),
        operational_fit=round(operational, 6),
    )
    total = sum(
        _WEIGHTS[name] * Decimal(str(getattr(components, name))) for name in _WEIGHTS
    )
    return round(float(total), 6), components, matched_requirements, profile_matches, unmet


def _confidence(
    *,
    score: float,
    coverage: float,
    unknown_count: int,
    margin: float,
    is_top: bool,
) -> str:
    if score < 0.4:
        return "insufficient_information"
    if unknown_count or coverage < 1:
        return "low"
    if is_top and score >= 0.55 and margin >= 0.05:
        return "high"
    return "medium"


def _reasons(
    product: ProductSearchCandidate,
    matched_requirements: list[str],
    profile_matches: list[str],
) -> list[str]:
    reasons = [f"Matches the stated need for {value}." for value in matched_requirements[:2]]
    reasons.extend(
        f"Addresses the permitted profile signal for {value}." for value in profile_matches[:2]
    )
    if len(reasons) < 2:
        reasons.append(f"Its catalog category is {product.category.replace('_', ' ')}.")
    if len(reasons) < 2:
        reasons.append(f"Its catalog lists {product.features[0]}.")
    return reasons[:4]


def _query_fingerprint(
    needs: CommercialCardNeeds,
    signals: AccountRankingSignals,
    candidates: list[ProductSearchCandidate],
) -> str:
    payload = {
        "needs": needs.model_dump(mode="json", by_alias=True),
        "signals": signals.model_dump(mode="json", by_alias=True),
        "candidates": [
            {"productId": item.product_id, "retrievalScore": item.retrieval_score}
            for item in candidates
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def rank_products(
    *,
    recommendation_id: str,
    tenant_id: str,
    subject_id: str,
    session_id: str,
    account_id: str,
    needs: CommercialCardNeeds,
    signals: AccountRankingSignals,
    candidates: list[ProductSearchCandidate],
    created_at: datetime,
) -> RecommendationSet:
    """Return a reproducible top three using only customer needs and allowed profile signals."""
    eligible = [
        product
        for product in candidates
        if product.product_id not in set(needs.excluded_product_ids)
    ]
    scored = [(_score(needs, signals, product), product) for product in eligible]
    scored.sort(key=lambda item: (-item[0][0], -item[0][1].capability_coverage, item[1].product_id))
    selected = scored[:3]
    margin = selected[0][0][0] - selected[1][0][0] if len(selected) > 1 else 1.0
    items: list[RecommendationItem] = []
    for index, (result, product) in enumerate(selected):
        total, breakdown, matched_requirements, profile_matches, unmet = result
        items.append(
            RecommendationItem(
                product_id=product.product_id,
                product_name=product.name,
                product_summary=product.summary,
                total_score=total,
                score_breakdown=breakdown,
                matched_needs=matched_requirements,
                matched_profile_signals=profile_matches,
                search_evidence=[
                    f"catalog category: {product.category}",
                    f"documented feature: {product.features[0]}",
                ],
                reasons=_reasons(product, matched_requirements, profile_matches),
                tradeoff=product.tradeoffs[0],
                unmet_needs=unmet,
                confidence=_confidence(
                    score=total,
                    coverage=breakdown.capability_coverage,
                    unknown_count=len(needs.unknown_fields),
                    margin=margin,
                    is_top=index == 0,
                ),
                terms_version=product.terms_version,
                terms_as_of=product.terms_as_of,
            )
        )
    status = (
        "insufficient_information"
        if not items or items[0].confidence == "insufficient_information"
        else "partial"
        if items[0].confidence == "low"
        else "complete"
    )
    catalog_version = candidates[0].catalog_version if candidates else "unavailable"
    return RecommendationSet(
        recommendation_id=recommendation_id,
        tenant_id=tenant_id,
        subject_id=subject_id,
        session_id=session_id,
        account_id=account_id,
        catalog_version=catalog_version,
        query_fingerprint=_query_fingerprint(needs, signals, candidates),
        created_at=created_at,
        status=status,
        items=items,
    )


__all__ = ["rank_products"]