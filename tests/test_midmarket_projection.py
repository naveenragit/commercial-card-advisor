from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    ProjectionCursorError,
    ProjectionEventType,
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import SessionBinding


class FakeProjectionRedis:
    def __init__(self) -> None:
        self.sequence = 0
        self.entries: list[tuple[str, dict[str, str]]] = []
        self.publish_options: tuple[int | None, int | None] | None = None
        self.read_block_intervals: list[int] = []
        self.values: dict[str, str] = {}
        self.deleted_keys: list[str] = []

    async def increment_value_async(
        self,
        key: str,
        *,
        ttl_seconds: int | None = None,
    ) -> int:
        assert "{session-a}" in key
        assert ttl_seconds == 60
        self.sequence += 1
        return self.sequence

    async def publish_event_async(
        self,
        stream_key: str,
        event_data: dict[str, str],
        *,
        max_length: int | None = None,
        ttl_seconds: int | None = None,
    ) -> str:
        assert "{session-a}" in stream_key
        cursor = f"1000-{len(self.entries)}"
        self.entries.append((cursor, event_data))
        self.publish_options = (max_length, ttl_seconds)
        return cursor

    async def read_stream_bounds_async(self, stream_key: str) -> tuple[str, str] | None:
        if not self.entries:
            return None
        return self.entries[0][0], self.entries[-1][0]

    async def read_events_blocking_async(
        self,
        stream_key: str,
        last_id: str = "$",
        block_ms: int = 30000,
        count: int = 1,
    ) -> list[object] | None:
        self.read_block_intervals.append(block_ms)
        selected = [entry for entry in self.entries if entry[0] > last_id][:count]
        return [(stream_key, selected)] if selected else None

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        assert ttl_seconds == 60
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def get_value_async(self, key: str) -> str | None:
        return self.values.get(key)

    async def delete_value_if_equals_async(self, key: str, expected_value: str) -> bool:
        if self.values.get(key) != expected_value:
            return False
        del self.values[key]
        return True

    async def delete_session_async(self, session_id: str) -> int:
        self.deleted_keys.append(session_id)
        return 1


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


def run_started_payload(agent_instance_id: str = "agent-a") -> dict[str, str]:
    return {"threadId": "session-a", "runId": agent_instance_id}


def replace_state(path: str, value: str) -> dict[str, list[dict[str, str]]]:
    return {"delta": [{"op": "replace", "path": path, "value": value}]}


@pytest.mark.asyncio
async def test_projection_is_persisted_with_sequence_and_bounded_retention(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)

    first = await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
        now=10,
    )
    second = await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.STATE_DELTA,
        payload=replace_state("/activeAgent", "Representative"),
        now=11,
    )

    assert first.event.sequence == 1
    assert second.event.sequence == 2
    assert second.event.client_value().get("tenantId") is None
    assert redis.publish_options == (5, 60)


@pytest.mark.asyncio
async def test_projection_replay_is_ordered_and_owner_checked(binding: SessionBinding) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )
    first = await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.TEXT_MESSAGE_CONTENT,
        payload={"messageId": "message-a", "delta": "hello"},
    )
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_FINISHED,
        payload={},
    )

    replay = await store.replay(binding, cursor=first.cursor, limit=5)

    assert [item.event.sequence for item in replay.events] == [3]
    with pytest.raises(ProjectionCursorError):
        await store.replay(replace(binding, subject="user-b"), cursor="0-0", limit=5)


@pytest.mark.asyncio
async def test_zero_wait_replay_uses_bounded_redis_read(binding: SessionBinding) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)

    replay = await store.replay(binding, cursor=None, limit=5, block_ms=0)

    assert replay.events == ()
    assert replay.cursor == "0-0"
    assert redis.read_block_intervals == [1]


@pytest.mark.asyncio
async def test_projection_clear_deletes_retained_session_keys(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)

    await store.clear(binding)

    assert redis.deleted_keys == [
        "midmarket-cards:projection:{session-a}:events",
        "midmarket-cards:projection:{session-a}:sequence",
    ]


@pytest.mark.asyncio
async def test_projection_reports_trimmed_and_future_cursors(binding: SessionBinding) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )

    trimmed = await store.replay(binding, cursor="999-0", limit=5)
    assert trimmed.gap is True
    assert trimmed.events == ()

    with pytest.raises(ProjectionCursorError):
        await store.replay(binding, cursor="2000-0", limit=5)


@pytest.mark.asyncio
async def test_projection_lifecycle_is_single_and_terminal(binding: SessionBinding) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )

    with pytest.raises(ProjectionCursorError):
        await store.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.RUN_STARTED,
            payload=run_started_payload(),
        )

    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_FINISHED,
        payload={},
    )
    with pytest.raises(ProjectionCursorError):
        await store.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.TEXT_MESSAGE_CONTENT,
            payload={"messageId": "message-a", "delta": "late"},
        )


@pytest.mark.asyncio
async def test_projection_survives_store_restart_and_cross_replica_read(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    writer = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    await writer.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )
    retained = await writer.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.STATE_DELTA,
        payload=replace_state("/activeAgent", "Representative"),
    )

    restarted_replica = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    replay = await restarted_replica.replay(binding, cursor="0-0", limit=5)

    assert [item.event.event_id for item in replay.events] == [
        redis_event.event.event_id
        for redis_event in (await writer.replay(binding, cursor="0-0", limit=5)).events
    ]
    assert replay.events[-1].event.event_id == retained.event.event_id
    with pytest.raises(ProjectionCursorError):
        await restarted_replica.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.RUN_STARTED,
            payload=run_started_payload(),
        )


@pytest.mark.asyncio
async def test_slow_projection_consumer_cannot_block_publication(
    binding: SessionBinding,
) -> None:
    class PausedReadRedis(FakeProjectionRedis):
        def __init__(self) -> None:
            super().__init__()
            self.read_started = asyncio.Event()
            self.release_read = asyncio.Event()

        async def read_events_blocking_async(self, *args, **kwargs):
            self.read_started.set()
            await self.release_read.wait()
            return await super().read_events_blocking_async(*args, **kwargs)

    redis = PausedReadRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )
    cursor = redis.entries[-1][0]

    replay_task = asyncio.create_task(
        store.replay(binding, cursor=cursor, limit=5, block_ms=30_000)
    )
    await redis.read_started.wait()
    retained = await asyncio.wait_for(
        store.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.STATE_DELTA,
            payload=replace_state("/status", "ready"),
        ),
        timeout=0.1,
    )

    assert retained.event.sequence == 2
    assert replay_task.done() is False
    redis.release_read.set()
    await replay_task


@pytest.mark.asyncio
async def test_empty_projection_blocks_until_first_event_arrives(
    binding: SessionBinding,
) -> None:
    class AwaitingFirstEventRedis(FakeProjectionRedis):
        def __init__(self) -> None:
            super().__init__()
            self.read_started = asyncio.Event()
            self.event_published = asyncio.Event()

        async def publish_event_async(self, *args, **kwargs):
            cursor = await super().publish_event_async(*args, **kwargs)
            self.event_published.set()
            return cursor

        async def read_events_blocking_async(self, *args, **kwargs):
            self.read_started.set()
            await self.event_published.wait()
            return await super().read_events_blocking_async(*args, **kwargs)

    redis = AwaitingFirstEventRedis()
    reader = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)
    writer = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)

    replay_task = asyncio.create_task(reader.replay(binding, cursor=None, limit=5, block_ms=30_000))
    await redis.read_started.wait()
    assert replay_task.done() is False

    retained = await writer.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )
    replay = await asyncio.wait_for(replay_task, timeout=0.1)

    assert [item.event.event_id for item in replay.events] == [retained.event.event_id]


@pytest.mark.asyncio
async def test_missing_stream_with_nonzero_cursor_requires_snapshot(
    binding: SessionBinding,
) -> None:
    store = RedisProjectionStore(FakeProjectionRedis(), max_events=5, ttl_seconds=60)

    replay = await store.replay(binding, cursor="1000-1", limit=5, block_ms=30_000)

    assert replay.gap is True
    assert replay.cursor is None


@pytest.mark.asyncio
async def test_oversized_projection_is_rejected_before_lifecycle_mutation(
    binding: SessionBinding,
) -> None:
    redis = FakeProjectionRedis()
    store = RedisProjectionStore(
        redis,
        max_events=5,
        max_event_bytes=256,
        ttl_seconds=60,
    )

    with pytest.raises(ValueError, match="byte limit"):
        await store.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.RUN_STARTED,
            payload={**run_started_payload(), "content": "x" * 1024},
        )

    assert redis.entries == []
    assert redis.values == {}


@pytest.mark.asyncio
async def test_failed_publication_rolls_back_lifecycle_claim_for_retry(
    binding: SessionBinding,
) -> None:
    class FailingOnceRedis(FakeProjectionRedis):
        def __init__(self) -> None:
            super().__init__()
            self.fail = True

        async def publish_event_async(self, *args, **kwargs):
            if self.fail:
                self.fail = False
                raise RuntimeError("synthetic Redis failure")
            return await super().publish_event_async(*args, **kwargs)

    redis = FailingOnceRedis()
    store = RedisProjectionStore(redis, max_events=5, ttl_seconds=60)

    with pytest.raises(RuntimeError, match="synthetic Redis failure"):
        await store.append(
            binding,
            agent_instance_id="agent-a",
            event_type=ProjectionEventType.RUN_STARTED,
            payload=run_started_payload(),
        )

    retained = await store.append(
        binding,
        agent_instance_id="agent-a",
        event_type=ProjectionEventType.RUN_STARTED,
        payload=run_started_payload(),
    )
    assert retained.event.type == "RUN_STARTED"
    assert len(redis.entries) == 1
