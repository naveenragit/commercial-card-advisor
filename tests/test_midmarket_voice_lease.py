from __future__ import annotations

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.voice_lease import (
    RedisVoiceSessionLease,
)


class FakeLeaseRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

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

    async def delete_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
    ) -> bool:
        if self.values.get(key) != expected_value:
            return False
        del self.values[key]
        return True

    async def expire_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        assert ttl_seconds == 60
        return self.values.get(key) == expected_value


@pytest.mark.asyncio
async def test_voice_lease_excludes_second_replica_and_requires_owner_token() -> None:
    redis = FakeLeaseRedis()
    first_replica = RedisVoiceSessionLease(redis, ttl_seconds=60)
    second_replica = RedisVoiceSessionLease(redis, ttl_seconds=60)

    first_token = await first_replica.acquire("session-a")

    assert first_token is not None
    assert await second_replica.acquire("session-a") is None
    assert await second_replica.release("session-a", "not-the-owner") is False
    assert await first_replica.release("session-a", first_token) is True
    assert await second_replica.acquire("session-a") is not None


@pytest.mark.asyncio
async def test_voice_lease_renews_only_for_current_owner() -> None:
    lease = RedisVoiceSessionLease(FakeLeaseRedis(), ttl_seconds=60)
    owner_token = await lease.acquire("session-a")

    assert owner_token is not None
    assert lease.renewal_interval_seconds == 20
    assert await lease.renew("session-a", "not-the-owner") is False
    assert await lease.renew("session-a", owner_token) is True