from __future__ import annotations

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    ProjectionEventType,
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_lifecycle import (
    start_voice_projection,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_publisher import (
    ProjectionPublisher,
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
async def test_publisher_retains_canonical_tool_result_and_handoff_order(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=20, ttl_seconds=60)
    agent_instance_id = await start_voice_projection(store, binding)
    publisher = ProjectionPublisher(
        store,
        binding,
        agent_instance_id=agent_instance_id,
    )

    await publisher.text_message(
        message_id="message-a",
        role="assistant",
        content="I will check the fictional catalog.",
        turn_id="turn-a",
    )
    await publisher.tool_call_start(
        tool_call_id="tool-a",
        tool_name="midmarket_card_products_search",
        parent_message_id="message-a",
        turn_id="turn-a",
    )
    await publisher.tool_call_args(
        tool_call_id="tool-a",
        delta='{"goals":["controls"]}',
        turn_id="turn-a",
    )
    await publisher.tool_call_end(tool_call_id="tool-a", turn_id="turn-a")
    result = await publisher.tool_call_result(
        message_id="tool-message-a",
        tool_call_id="tool-a",
        content='{"candidateCount":3}',
        turn_id="turn-a",
    )
    custom, state = await publisher.handoff(
        previous_agent="Representative",
        active_agent="ProductAdvisor",
        turn_id="turn-a",
    )

    replay = await store.replay(binding, cursor="0-0", limit=20)
    event_types = [event.event.type for event in replay.events]
    assert event_types == [
        "RUN_STARTED",
        "TEXT_MESSAGE_START",
        "TEXT_MESSAGE_CONTENT",
        "TEXT_MESSAGE_END",
        "TOOL_CALL_START",
        "TOOL_CALL_ARGS",
        "TOOL_CALL_END",
        "TOOL_CALL_RESULT",
        "CUSTOM",
        "STATE_DELTA",
    ]
    assert event_types.index("TOOL_CALL_RESULT") > event_types.index("TOOL_CALL_END")
    assert result.event.payload["toolCallId"] == "tool-a"
    assert custom.event.payload["name"] == "agent_handoff"
    assert state.event.payload["delta"][0]["path"] == "/activeAgent"


@pytest.mark.asyncio
async def test_invalid_patch_and_custom_event_fail_before_persistence(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=10, ttl_seconds=60)
    agent_instance_id = await start_voice_projection(store, binding)
    publisher = ProjectionPublisher(
        store,
        binding,
        agent_instance_id=agent_instance_id,
    )

    with pytest.raises(ValueError, match="STATE_DELTA"):
        await publisher.state_delta([{"op": "replace", "path": "/status"}])
    with pytest.raises(ValueError, match="CUSTOM"):
        await publisher.custom("service_degraded", {"code": "search_unavailable"})

    assert redis.sequence == 1
    assert len(redis.entries) == 1


@pytest.mark.asyncio
async def test_terminal_publication_failure_can_be_retried(
    binding: SessionBinding,
) -> None:
    class FailingTerminalOnceRedis(FakeProjectionRedis):
        def __init__(self) -> None:
            super().__init__()
            self.fail_terminal = True

        async def publish_event_async(self, stream_key, event_data, **kwargs):
            if self.fail_terminal and "RUN_FINISHED" in event_data["event"]:
                self.fail_terminal = False
                raise RuntimeError("synthetic terminal failure")
            return await super().publish_event_async(stream_key, event_data, **kwargs)

    redis = FailingTerminalOnceRedis()
    store = RedisProjectionStore(redis, max_events=10, ttl_seconds=60)
    agent_instance_id = await start_voice_projection(store, binding)

    with pytest.raises(RuntimeError, match="terminal failure"):
        await store.append(
            binding,
            agent_instance_id=agent_instance_id,
            event_type=ProjectionEventType.RUN_FINISHED,
            payload={},
        )
    retained = await store.append(
        binding,
        agent_instance_id=agent_instance_id,
        event_type=ProjectionEventType.RUN_FINISHED,
        payload={},
    )

    assert retained.event.type == "RUN_FINISHED"
    assert [event.event.type for event in (await store.replay(
        binding, cursor="0-0", limit=10
    )).events] == ["RUN_STARTED", "RUN_FINISHED"]


class RecordingMetrics:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def record_append(self, event_type: str) -> None:
        self.calls.append(("append", event_type))

    def record_attach(self, *, reconnect: bool) -> None:
        self.calls.append(("attach", reconnect))

    def record_replay(self, count: int) -> None:
        self.calls.append(("replay", count))

    def record_gap(self) -> None:
        self.calls.append(("gap", None))

    def record_lag(self, lag_seconds: int) -> None:
        self.calls.append(("lag", lag_seconds))


@pytest.mark.asyncio
async def test_projection_metrics_contain_only_type_counts_and_lag(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    metrics = RecordingMetrics()
    store = RedisProjectionStore(
        redis,
        max_events=10,
        ttl_seconds=60,
        metrics=metrics,
    )
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload={"threadId": "session-a", "runId": "agent-a"},
        now=10,
    )
    await store.replay(binding, cursor="0-0", limit=10)
    await store.replay(binding, cursor="999-0", limit=10)

    assert metrics.calls[0] == ("append", "RUN_STARTED")
    assert ("replay", 1) in metrics.calls
    assert ("gap", None) in metrics.calls
    assert all(
        isinstance(value, (int, str)) or value is None for _, value in metrics.calls
    )
    serialized = repr(metrics.calls)
    assert binding.session_id not in serialized
    assert binding.subject not in serialized
    assert binding.account_id not in serialized