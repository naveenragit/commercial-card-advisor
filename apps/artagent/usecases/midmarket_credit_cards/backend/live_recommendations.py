"""First-audio-triggered recommendation refreshes for managed phone sessions."""

from __future__ import annotations

import asyncio
import re
import time
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar

from apps.artagent.backend.registries.toolstore import ToolExecutionContext
from utils.ml_logging import get_logger

from .application.recommendations import RecommendationContext, create_recommendations
from .domain.models import (
    CommercialCardAccountProfile,
    CommercialCardNeeds,
    Goal,
    NeedEvidence,
    RecommendationSet,
    SpendCategory,
)
from .projection_publisher import ProjectionPublisher
from .resources import MidmarketCardsDataResources

logger = get_logger(__name__)
_Value = TypeVar("_Value")

ASSISTANT_AUDIO_QUERY_DELAY_SECONDS = 0.4
RECOMMENDATION_QUERY_MIN_INTERVAL_SECONDS = 3.0

_CATEGORY_GOALS: dict[SpendCategory, Goal] = {
    SpendCategory.TRAVEL: Goal.TRAVEL,
    SpendCategory.DINING: Goal.DINING,
    SpendCategory.FUEL: Goal.FLEET,
    SpendCategory.MAINTENANCE: Goal.FLEET,
    SpendCategory.PROCUREMENT: Goal.PROCUREMENT,
    SpendCategory.SOFTWARE: Goal.PROCUREMENT,
    SpendCategory.INVENTORY: Goal.PROCUREMENT,
    SpendCategory.HEALTHCARE: Goal.PROCUREMENT,
}

_TRANSCRIPT_CATEGORIES: tuple[tuple[SpendCategory, tuple[str, ...]], ...] = (
    (SpendCategory.TRAVEL, ("travel", "flight", "hotel", "airfare", "lounge")),
    (SpendCategory.DINING, ("dining", "dinner", "restaurant", "meal")),
    (SpendCategory.FUEL, ("fuel", "gas", "diesel", "charging")),
    (SpendCategory.MAINTENANCE, ("maintenance", "repair", "vehicle")),
    (SpendCategory.PROCUREMENT, ("procurement", "supplier", "purchasing", "vendor")),
    (SpendCategory.SOFTWARE, ("software", "subscription", "cloud")),
    (SpendCategory.INVENTORY, ("inventory", "stock", "wholesale")),
    (SpendCategory.HEALTHCARE, ("healthcare", "medical", "clinical")),
)


def _append_unique(
    values: list[_Value],
    value: _Value,
    *,
    limit: int,
) -> None:
    if value not in values and len(values) < limit:
        values.append(value)


def _top_transaction_categories(
    account: CommercialCardAccountProfile,
) -> list[SpendCategory]:
    totals: defaultdict[SpendCategory, Decimal] = defaultdict(Decimal)
    for transaction in account.recent_transactions:
        if transaction.transaction_type == "purchase":
            totals[transaction.category] += transaction.amount.amount
    return [
        category
        for category, _amount in sorted(
            totals.items(),
            key=lambda item: (-item[1], item[0].value),
        )[:5]
    ]


def _strip_demo_qualifier(text: str) -> str:
    """Drop the seeded catalog's 'fictional' label from console display text."""
    return re.sub(r"\bfictional\b\s*", "", text, flags=re.IGNORECASE).strip()


def _format_product_search_result(candidates: list[Any]) -> str:
    """Render every catalog product returned by the search for the console."""
    if not candidates:
        return "No matching products were found in the catalog."
    lines = [f"Found {len(candidates)} product(s) in the catalog:"]
    for candidate in candidates:
        category = str(getattr(candidate, "category", "")).replace("_", " ").strip()
        features = getattr(candidate, "features", None) or []
        feature = str(features[0]) if features else ""
        line = f"• {getattr(candidate, 'name', 'Unknown product')}"
        if category:
            line += f" — {category}"
        if feature:
            line += f"; {feature}"
        lines.append(line)
    return _strip_demo_qualifier("\n".join(lines))


def _format_recommendation_result(items: list[Any]) -> str:
    """Render the ranked, suitable products with fit scores for the console."""
    if not items:
        return "No products matched the current needs."
    lines = [f"Ranked {len(items)} suitable product(s):"]
    for index, item in enumerate(items, start=1):
        try:
            pct = round(float(item.total_score) * 100)
        except (TypeError, ValueError):
            pct = 0
        reasons = getattr(item, "reasons", None) or []
        reason = str(reasons[0]) if reasons else ""
        line = f"{index}. {getattr(item, 'product_name', 'Unknown product')} — {pct}% fit"
        if reason:
            line += f"; {reason}"
        lines.append(line)
    return _strip_demo_qualifier("\n".join(lines))


def build_live_recommendation_needs(
    account: CommercialCardAccountProfile,
    transcript: str,
    *,
    turn_id: str,
) -> CommercialCardNeeds:
    """Merge bounded caller intent with account-owned transaction category signals."""
    normalized = transcript.casefold()
    categories: list[SpendCategory] = []
    goals: list[Goal] = []

    for category, keywords in _TRANSCRIPT_CATEGORIES:
        if any(keyword in normalized for keyword in keywords):
            _append_unique(categories, category, limit=12)
            _append_unique(goals, _CATEGORY_GOALS[category], limit=7)

    for category in _top_transaction_categories(account):
        _append_unique(categories, category, limit=12)
        category_goal = _CATEGORY_GOALS.get(category)
        if category_goal is not None:
            _append_unique(goals, category_goal, limit=7)

    profile = account.need_profile
    for enabled, goal in (
        (profile.travel, Goal.TRAVEL),
        (profile.vendor_controls, Goal.CONTROLS),
        (profile.fleet, Goal.FLEET),
        (profile.virtual_cards, Goal.VIRTUAL_CARDS),
    ):
        if enabled:
            _append_unique(goals, goal, limit=7)

    if any(keyword in normalized for keyword in ("reward", "cashback", "points", "miles")):
        _append_unique(goals, Goal.REWARDS, limit=7)
    if any(keyword in normalized for keyword in ("working capital", "cash flow", "payment plan")):
        _append_unique(goals, Goal.WORKING_CAPITAL, limit=7)
    if any(keyword in normalized for keyword in ("control", "single-use", "virtual card")):
        _append_unique(goals, Goal.CONTROLS, limit=7)
    if "virtual card" in normalized or "single-use" in normalized:
        _append_unique(goals, Goal.VIRTUAL_CARDS, limit=7)
    if not goals:
        goals.append(Goal.REWARDS)

    has_cross_border_activity = any(
        transaction.original_currency is not None for transaction in account.recent_transactions
    )
    cross_border_stated = any(
        keyword in normalized
        for keyword in ("foreign", "international", "overseas", "cross-border")
    )
    fee_stated = any(
        keyword in normalized
        for keyword in ("fee", "charged", "annual", "late", "returned payment", "cash advance")
    )
    reward_preference = "unknown"
    if "cashback" in normalized:
        reward_preference = "cashback"
    elif "points" in normalized or "miles" in normalized:
        reward_preference = "points"
    elif Goal.TRAVEL in goals and "reward" in normalized:
        reward_preference = "travel"

    return CommercialCardNeeds(
        schema_version=1,
        primary_goals=goals,
        spend_categories=categories,
        international_travel=(
            True
            if Goal.TRAVEL in goals and (cross_border_stated or has_cross_border_activity)
            else None
        ),
        cross_border_spend=cross_border_stated or has_cross_border_activity,
        fee_sensitivity="high" if fee_stated else "medium",
        reward_preference=reward_preference,
        intro_offer_preference=("important" if "0%" in normalized else "unknown"),
        evidence=[NeedEvidence(turn_id=turn_id, statement=transcript.strip()[:240])],
    )


class LiveRecommendationScheduler:
    """Serialize first-audio delays and throttle query starts for one voice session."""

    def __init__(
        self,
        *,
        delay_seconds: float = ASSISTANT_AUDIO_QUERY_DELAY_SECONDS,
        min_interval_seconds: float = RECOMMENDATION_QUERY_MIN_INTERVAL_SECONDS,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if delay_seconds < 0 or min_interval_seconds < 0:
            raise ValueError("Recommendation timing safeguards cannot be negative")
        self._delay_seconds = delay_seconds
        self._min_interval_seconds = min_interval_seconds
        self._clock = clock
        self._sleep = sleep
        self._last_query_started_at: float | None = None
        self._slot_lock = asyncio.Lock()

    async def wait_for_query_slot(self) -> float:
        """Wait from actual first audio, then enforce the per-session query interval."""
        await self._sleep(self._delay_seconds)
        async with self._slot_lock:
            if self._last_query_started_at is not None:
                remaining = self._last_query_started_at + self._min_interval_seconds - self._clock()
                if remaining > 0:
                    await self._sleep(remaining)
            started_at = self._clock()
            self._last_query_started_at = started_at
            return started_at

    async def refresh(
        self,
        context: ToolExecutionContext,
        *,
        transcript: str,
        turn_id: str,
    ) -> RecommendationSet | None:
        """Create and project one live recommendation without blocking phone audio."""
        resources = context.repositories
        publisher = context.projection
        if not isinstance(resources, MidmarketCardsDataResources) or not isinstance(
            publisher,
            ProjectionPublisher,
        ):
            return None

        await self.wait_for_query_slot()
        search_call_id = f"live-search-{uuid.uuid4().hex}"
        recommendation_call_id = f"live-recommendation-{uuid.uuid4().hex}"
        try:
            await publisher.tool_call_start(
                tool_call_id=search_call_id,
                tool_name="midmarket_card_products_search",
                turn_id=turn_id,
            )
            company = resources.catalog.resolve(context.account_id)
            account = await resources.accounts.get_owned_account(
                tenant_id=company.source_tenant_id,
                subject_id=company.source_subject_id,
                account_id=context.account_id,
            )
            needs = build_live_recommendation_needs(account, transcript, turn_id=turn_id)
            # Product information search: query the product catalog (Azure AI Search)
            # and surface every candidate it returned so the console shows the real
            # search output, not just a count.
            candidates = await resources.products.search(
                needs,
                as_of=datetime.now(UTC).date(),
            )
            await publisher.tool_call_end(tool_call_id=search_call_id, turn_id=turn_id)
            await publisher.tool_call_result(
                message_id=f"live-tr-{uuid.uuid4().hex}",
                tool_call_id=search_call_id,
                content=_format_product_search_result(candidates),
                turn_id=turn_id,
            )
            await publisher.tool_call_start(
                tool_call_id=recommendation_call_id,
                tool_name="midmarket_card_recommendations_create",
                turn_id=turn_id,
            )
            created_at = datetime.now(UTC)
            recommendation = await create_recommendations(
                context=RecommendationContext(
                    tenant_id=context.tenant_id,
                    subject_id=context.subject,
                    session_id=context.session_id,
                    account_id=context.account_id,
                    account_source_tenant_id=company.source_tenant_id,
                    account_source_subject_id=company.source_subject_id,
                ),
                recommendation_id=f"recommendation_live_{uuid.uuid4().hex}",
                needs=needs,
                accounts=resources.accounts,
                products=resources.products,
                recommendations=resources.recommendations,
                created_at=created_at,
            )
            await publisher.tool_call_end(
                tool_call_id=recommendation_call_id,
                turn_id=turn_id,
            )
            # Recommendation ranking: surface the ranked suitable products with
            # their fit scores and the top reason.
            await publisher.tool_call_result(
                message_id=f"live-tr-{uuid.uuid4().hex}",
                tool_call_id=recommendation_call_id,
                content=_format_recommendation_result(recommendation.items),
                turn_id=turn_id,
            )
            await publisher.state_delta(
                [
                    {
                        "op": "replace",
                        "path": "/recommendation",
                        "value": {
                            "resourceId": recommendation.recommendation_id,
                            "resourceVersion": int(created_at.timestamp()),
                        },
                    }
                ],
                turn_id=turn_id,
            )
            return recommendation
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "Live recommendation refresh failed session=%s",
                context.session_id,
                exc_info=True,
            )
            return None


__all__ = [
    "ASSISTANT_AUDIO_QUERY_DELAY_SECONDS",
    "LiveRecommendationScheduler",
    "RECOMMENDATION_QUERY_MIN_INTERVAL_SECONDS",
    "build_live_recommendation_needs",
]
