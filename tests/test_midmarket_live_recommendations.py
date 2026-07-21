from __future__ import annotations

import pytest
from apps.artagent.backend.registries.toolstore import ToolExecutionContext
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    Goal,
    SpendCategory,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.demo_catalog import (
    DemoCompanyCatalog,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.live_recommendations import (
    LiveRecommendationScheduler,
    build_live_recommendation_needs,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_lifecycle import (
    start_voice_projection,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_publisher import (
    ProjectionPublisher,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.resources import (
    MidmarketCardsDataResources,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    SessionBinding,
)

from tests.test_midmarket_projection import FakeProjectionRedis
from tests.test_midmarket_ranking import _candidates


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class FakeAccounts:
    def __init__(self, account) -> None:
        self.account = account

    async def get_owned_account(self, **_kwargs):
        return self.account


class FakeProducts:
    def __init__(self) -> None:
        self.needs = []

    async def search(self, needs, *, as_of):
        self.needs.append((needs, as_of))
        return _candidates()


class FakeRecommendations:
    def __init__(self) -> None:
        self.saved = []

    async def save(self, recommendation) -> None:
        self.saved.append(recommendation)


def test_live_needs_merge_conversation_with_transaction_categories() -> None:
    account = next(
        account
        for account in load_curated_dataset().accounts
        if account.account_id == "account_lantern_peak"
    )

    needs = build_live_recommendation_needs(
        account,
        "Why was I charged a foreign fee, and can we earn rewards on client dinners?",
        turn_id="turn-priya-1",
    )

    assert Goal.TRAVEL in needs.primary_goals
    assert Goal.DINING in needs.primary_goals
    assert Goal.REWARDS in needs.primary_goals
    assert SpendCategory.TRAVEL in needs.spend_categories
    assert SpendCategory.DINING in needs.spend_categories
    assert needs.cross_border_spend is True
    assert needs.international_travel is True
    assert needs.fee_sensitivity == "high"
    assert needs.evidence[0].statement.startswith("Why was I charged")


async def test_live_scheduler_waits_after_audio_and_throttles_query_starts() -> None:
    fake_time = FakeTime()
    scheduler = LiveRecommendationScheduler(
        clock=fake_time.monotonic,
        sleep=fake_time.sleep,
    )

    first_started_at = await scheduler.wait_for_query_slot()
    second_started_at = await scheduler.wait_for_query_slot()

    assert first_started_at == pytest.approx(0.4)
    assert second_started_at == pytest.approx(3.4)
    assert fake_time.sleeps == pytest.approx([0.4, 0.4, 2.6])


async def test_live_scheduler_persists_and_projects_owner_bound_recommendation() -> None:
    dataset = load_curated_dataset()
    account = next(
        account for account in dataset.accounts if account.account_id == "account_lantern_peak"
    )
    binding = SessionBinding(
        session_id="session-a",
        tenant_id="browser-tenant",
        subject="browser-user",
        account_id=account.account_id,
        scenario="midmarket_credit_cards",
        orchestration_mode="speech_cascade",
        created_at=1,
        expires_at=3601,
    )
    projection_store = RedisProjectionStore(
        FakeProjectionRedis(),
        max_events=20,
        ttl_seconds=60,
    )
    publisher = ProjectionPublisher(
        projection_store,
        binding,
        agent_instance_id=await start_voice_projection(projection_store, binding),
    )
    products = FakeProducts()
    recommendations = FakeRecommendations()
    resources = MidmarketCardsDataResources(
        catalog=DemoCompanyCatalog.from_dataset(dataset),
        accounts=FakeAccounts(account),
        fee_credits=object(),
        products=products,
        recommendations=recommendations,
        consents=object(),
        referrals=object(),
    )
    context = ToolExecutionContext(
        tenant_id=binding.tenant_id,
        subject=binding.subject,
        session_id=binding.session_id,
        account_id=binding.account_id,
        correlation_id=binding.session_id,
        orchestration_mode=binding.orchestration_mode,
        repositories=resources,
        projection=publisher,
    )
    scheduler = LiveRecommendationScheduler(
        delay_seconds=0,
        min_interval_seconds=0,
    )

    result = await scheduler.refresh(
        context,
        transcript="Explain the foreign fee and recommend a card for client dinners.",
        turn_id="turn-priya-1",
    )

    assert result is not None
    assert recommendations.saved == [result]
    assert products.needs[0][0].cross_border_spend is True
    replay = await projection_store.replay(binding, cursor="0-0", limit=20)
    assert [event.event.type for event in replay.events] == [
        "RUN_STARTED",
        "TOOL_CALL_START",
        "TOOL_CALL_END",
        "TOOL_CALL_RESULT",
        "TOOL_CALL_START",
        "TOOL_CALL_END",
        "TOOL_CALL_RESULT",
        "STATE_DELTA",
    ]
    state_payload = replay.events[-1].event.payload
    assert state_payload["delta"][0]["path"] == "/recommendation"
    assert state_payload["delta"][0]["value"]["resourceId"] == result.recommendation_id
    assert "recentTransactions" not in str(state_payload)
    result_events = [
        event.event for event in replay.events if event.event.type == "TOOL_CALL_RESULT"
    ]
    search_content = result_events[0].payload["content"]
    recommendation_content = result_events[1].payload["content"]
    assert "product(s) in the catalog" in search_content
    assert "% fit" in recommendation_content
    assert "fictional" not in search_content.lower()
    assert "fictional" not in recommendation_content.lower()
