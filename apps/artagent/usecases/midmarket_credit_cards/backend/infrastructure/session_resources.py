"""Owner-qualified retained recommendation and consent state."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Protocol

from ..domain.errors import DependencyUnavailableError
from ..domain.models import ConsentEvent, RecommendationSet, SessionFeeCredit


class RedisValueStore(Protocol):
    """Redis operations required by retained session resources."""

    async def get_value_async(self, key: str) -> str | None: ...

    async def set_value_async(
        self,
        key: str,
        value: str,
        ttl_seconds: int | None = None,
    ) -> bool: ...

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


def _resource_key(kind: str, *parts: str) -> str:
    digest = hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
    return f"midmarket-cards:{kind}:{digest}"


class RedisRecommendationStore:
    """Retain complete recommendation resources under their full owner/session tuple."""

    def __init__(self, redis: RedisValueStore, *, ttl_seconds: int = 3600) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Recommendation retention must be positive")
        self._redis = redis
        self._ttl_seconds = ttl_seconds

    async def save(self, recommendation: RecommendationSet) -> None:
        """Save one recommendation for session rehydration and referral validation."""
        try:
            stored = await self._redis.set_value_async(
                self._key(
                    recommendation.tenant_id,
                    recommendation.subject_id,
                    recommendation.session_id,
                    recommendation.recommendation_id,
                ),
                recommendation.model_dump_json(by_alias=True),
                ttl_seconds=self._ttl_seconds,
            )
        except RuntimeError as exc:
            raise DependencyUnavailableError("Recommendation storage is unavailable") from exc
        if not stored:
            raise DependencyUnavailableError("Recommendation storage is unavailable")

    async def get_owned(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        recommendation_id: str,
    ) -> RecommendationSet | None:
        """Read a recommendation only through its complete owner/session tuple."""
        try:
            payload = await self._redis.get_value_async(
                self._key(tenant_id, subject_id, session_id, recommendation_id)
            )
        except RuntimeError as exc:
            raise DependencyUnavailableError("Recommendation storage is unavailable") from exc
        return RecommendationSet.model_validate_json(payload) if payload else None

    @staticmethod
    def _key(
        tenant_id: str,
        subject_id: str,
        session_id: str,
        recommendation_id: str,
    ) -> str:
        return _resource_key(
            "recommendation",
            tenant_id,
            subject_id,
            session_id,
            recommendation_id,
        )


class RedisFeeCreditStore:
    """Retain one synthetic fee credit under its complete owner/session tuple."""

    def __init__(self, redis: RedisValueStore, *, ttl_seconds: int = 3600) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Fee credit retention must be positive")
        self._redis = redis
        self._ttl_seconds = ttl_seconds

    async def create(self, credit: SessionFeeCredit) -> SessionFeeCredit:
        """Create one credit per session, returning the existing credit on retry."""
        key = self._key(
            credit.tenant_id,
            credit.subject_id,
            credit.session_id,
            credit.account_id,
        )
        payload = credit.model_dump_json(by_alias=True)
        try:
            stored = await self._redis.set_value_if_absent_async(
                key,
                payload,
                ttl_seconds=self._ttl_seconds,
            )
            if stored:
                return credit
            existing = await self._redis.get_value_async(key)
        except RuntimeError as exc:
            raise DependencyUnavailableError("Fee credit storage is unavailable") from exc
        if existing is None:
            raise DependencyUnavailableError("Fee credit storage is unavailable")
        return SessionFeeCredit.model_validate_json(existing)

    async def get_owned(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
    ) -> SessionFeeCredit | None:
        """Read a credit only through its complete owner/session/account tuple."""
        try:
            payload = await self._redis.get_value_async(
                self._key(tenant_id, subject_id, session_id, account_id)
            )
        except RuntimeError as exc:
            raise DependencyUnavailableError("Fee credit storage is unavailable") from exc
        return SessionFeeCredit.model_validate_json(payload) if payload else None

    async def clear(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
    ) -> None:
        """Delete the session credit immediately when the demo is reset."""
        key = self._key(tenant_id, subject_id, session_id, account_id)
        try:
            payload = await self._redis.get_value_async(key)
            if payload is not None:
                await self._redis.delete_value_if_equals_async(key, payload)
        except RuntimeError as exc:
            raise DependencyUnavailableError("Fee credit storage is unavailable") from exc

    @staticmethod
    def _key(tenant_id: str, subject_id: str, session_id: str, account_id: str) -> str:
        return _resource_key("fee-credit", tenant_id, subject_id, session_id, account_id)


class RedisConsentStore:
    """Retain short-lived consent and consume it once with compare-delete semantics."""

    def __init__(self, redis: RedisValueStore, *, maximum_ttl_seconds: int = 900) -> None:
        if maximum_ttl_seconds <= 0:
            raise ValueError("Consent retention must be positive")
        self._redis = redis
        self._maximum_ttl_seconds = maximum_ttl_seconds

    async def create(self, consent: ConsentEvent, *, now: datetime) -> None:
        """Persist a new unconsumed consent event for its remaining bounded lifetime."""
        remaining = int((consent.expires_at - now).total_seconds())
        if remaining <= 0 or remaining > self._maximum_ttl_seconds:
            raise ValueError("Consent lifetime is invalid")
        payload = consent.model_dump_json(by_alias=True)
        try:
            stored = await self._redis.set_value_if_absent_async(
                self._key(
                    consent.consent_event_id,
                    consent.tenant_id,
                    consent.subject_id,
                    consent.session_id,
                    consent.account_id,
                    consent.recommendation_id,
                ),
                payload,
                ttl_seconds=remaining,
            )
        except RuntimeError as exc:
            raise DependencyUnavailableError("Consent storage is unavailable") from exc
        if not stored:
            raise DependencyUnavailableError("Consent storage is unavailable")

    async def consume(
        self,
        *,
        consent_event_id: str,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
        recommendation_id: str,
        product_ids: tuple[str, ...],
        disclosure_versions: tuple[str, ...],
        now: datetime,
    ) -> ConsentEvent | None:
        """Consume exact matching consent once without exposing another owner's value."""
        key = self._key(
            consent_event_id,
            tenant_id,
            subject_id,
            session_id,
            account_id,
            recommendation_id,
        )
        try:
            payload = await self._redis.get_value_async(key)
        except RuntimeError as exc:
            raise DependencyUnavailableError("Consent storage is unavailable") from exc
        if payload is None:
            return None
        try:
            consent = ConsentEvent.model_validate_json(payload)
        except ValueError:
            return None
        if (
            consent.used_at is not None
            or now >= consent.expires_at
            or tuple(sorted(consent.product_ids)) != product_ids
            or tuple(sorted(consent.disclosure_versions)) != disclosure_versions
        ):
            return None
        try:
            deleted = await self._redis.delete_value_if_equals_async(key, payload)
        except RuntimeError as exc:
            raise DependencyUnavailableError("Consent storage is unavailable") from exc
        if not deleted:
            return None
        return consent.model_copy(update={"used_at": now.astimezone(UTC)})

    @staticmethod
    def _key(
        consent_event_id: str,
        tenant_id: str,
        subject_id: str,
        session_id: str,
        account_id: str,
        recommendation_id: str,
    ) -> str:
        return _resource_key(
            "consent",
            tenant_id,
            subject_id,
            session_id,
            account_id,
            recommendation_id,
            consent_event_id,
        )


__all__ = ["RedisConsentStore", "RedisFeeCreditStore", "RedisRecommendationStore"]
