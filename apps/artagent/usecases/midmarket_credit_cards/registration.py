"""Packaged registration for the mid-market commercial cards vertical."""

from __future__ import annotations

from pathlib import Path

from apps.artagent.backend.registries.usecases import UseCaseRegistration
from apps.artagent.usecases.midmarket_credit_cards.backend.api import router
from apps.artagent.usecases.midmarket_credit_cards.exposure import (
    is_midmarket_cards_exposed,
)

_ROOT = Path(__file__).resolve().parent

REGISTRATION = UseCaseRegistration(
    name="midmarket_credit_cards",
    display_name="Mid-Market Commercial Cards",
    navigation_path="/midmarket-cards",
    is_exposed=is_midmarket_cards_exposed,
    agent_roots=(_ROOT / "agents",),
    scenario_roots=(_ROOT / "scenarios",),
    tool_modules=("apps.artagent.usecases.midmarket_credit_cards.tools",),
    tool_names=(
        "midmarket_card_account_get",
        "midmarket_card_fee_credit",
        "midmarket_card_products_search",
        "midmarket_card_recommendations_create",
        "midmarket_card_products_compare",
        "midmarket_card_current_card_compare",
        "midmarket_card_referral_create",
    ),
    api_router=router,
    api_prefix="/usecases/midmarket-credit-cards",
    evaluation_root=_ROOT / "evaluations",
)

__all__ = ["REGISTRATION"]
