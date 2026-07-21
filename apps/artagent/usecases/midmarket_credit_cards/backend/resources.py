"""Process-owned data resources shared by REST routes and agent tools."""

from __future__ import annotations

from dataclasses import dataclass

from .infrastructure.account_repository import AccountRepository
from .infrastructure.demo_catalog import DemoCompanyCatalog
from .infrastructure.referral_repository import ReferralRepository
from .infrastructure.search_repository import ProductSearchRepository
from .infrastructure.session_resources import (
    RedisConsentStore,
    RedisFeeCreditStore,
    RedisRecommendationStore,
)


@dataclass(frozen=True, slots=True)
class MidmarketCardsDataResources:
    """Repositories with clients created once during application startup."""

    catalog: DemoCompanyCatalog
    accounts: AccountRepository
    fee_credits: RedisFeeCreditStore
    products: ProductSearchRepository
    recommendations: RedisRecommendationStore
    consents: RedisConsentStore
    referrals: ReferralRepository


__all__ = ["MidmarketCardsDataResources"]
