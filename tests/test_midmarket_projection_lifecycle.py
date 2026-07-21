from __future__ import annotations

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_lifecycle import (
    finish_voice_projection,
    start_voice_projection,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import SessionBinding
from tests.test_midmarket_projection import FakeProjectionRedis


@pytest.fixture
def binding() -> SessionBinding:
    return SessionBinding(
        session_id="session-a",
        tenant_id="tenant-a",
        subject="user-a",
        account_id="account-a",
        scenario="midmarket_credit_cards",
        orchestration_mode="voice_live",
        created_at=1,
        expires_at=3601,
    )


@pytest.mark.asyncio
async def test_reconnect_creates_fresh_agent_instance_and_one_terminal_each(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=10, ttl_seconds=60)

    first = await start_voice_projection(store, binding)
    await finish_voice_projection(store, binding, agent_instance_id=first)
    second = await start_voice_projection(store, binding)
    await finish_voice_projection(
        store,
        binding,
        agent_instance_id=second,
        error_code="voice_session_failed",
    )

    replay = await store.replay(binding, cursor="0-0", limit=10)
    assert first != second
    assert [item.event.type for item in replay.events] == [
        "RUN_STARTED",
        "RUN_FINISHED",
        "RUN_STARTED",
        "RUN_ERROR",
    ]
    assert replay.events[-1].event.payload == {
        "message": "Voice session ended unexpectedly",
        "code": "voice_session_failed",
    }