"""Cross-replica ownership lease for the single voice orchestrator in a session."""

from __future__ import annotations

import uuid
from typing import Protocol


class VoiceLeaseRedis(Protocol):
    """Atomic Redis operations required by the voice lease."""

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool: ...

    async def delete_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
    ) -> bool: ...

    async def expire_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
        *,
        ttl_seconds: int,
    ) -> bool: ...


class RedisVoiceSessionLease:
    """Acquire and release one token-owned voice attachment per session."""

    _KEY_PREFIX = "midmarket-cards:voice-owner:"

    def __init__(self, redis_manager: VoiceLeaseRedis, *, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Voice lease lifetime must be positive")
        self._redis = redis_manager
        self._ttl_seconds = ttl_seconds

    @property
    def renewal_interval_seconds(self) -> float:
        """Return an interval that renews well before lease expiry."""
        return max(1.0, self._ttl_seconds / 3)

    async def acquire(self, session_id: str) -> str | None:
        """Return a new owner token, or ``None`` when another owner is active."""
        token = uuid.uuid4().hex
        acquired = await self._redis.set_value_if_absent_async(
            self._key(session_id),
            token,
            ttl_seconds=self._ttl_seconds,
        )
        return token if acquired else None

    async def release(self, session_id: str, owner_token: str) -> bool:
        """Release only the lease owned by ``owner_token``."""
        return await self._redis.delete_value_if_equals_async(
            self._key(session_id),
            owner_token,
        )

    async def renew(self, session_id: str, owner_token: str) -> bool:
        """Extend a lease only while ``owner_token`` remains its owner."""
        return await self._redis.expire_value_if_equals_async(
            self._key(session_id),
            owner_token,
            ttl_seconds=self._ttl_seconds,
        )

    @classmethod
    def _key(cls, session_id: str) -> str:
        return f"{cls._KEY_PREFIX}{{{session_id}}}"