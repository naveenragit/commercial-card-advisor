"""Owner-scoped durable referral persistence."""

from __future__ import annotations

from datetime import timezone
from typing import Any, Protocol

from pymongo.errors import DuplicateKeyError, PyMongoError

from ..application.referrals import StoredReferral
from ..domain.errors import DependencyUnavailableError, IdempotencyConflictError
from ..domain.models import ReferralRecord


class ReferralCollection(Protocol):
    async def find_one(self, filter: dict[str, object]) -> dict[str, Any] | None: ...

    async def insert_one(self, document: dict[str, object]) -> Any: ...


class ReferralRepository:
    """Persist referrals with owner-bound idempotency and consent evidence."""

    def __init__(self, collection: ReferralCollection) -> None:
        self._collection = collection

    @staticmethod
    def _owner_key(
        *,
        tenant_id: str,
        subject_id: str,
        idempotency_key: str,
    ) -> dict[str, object]:
        return {
            "tenantId": tenant_id,
            "subjectId": subject_id,
            "idempotencyKey": idempotency_key,
        }

    @staticmethod
    def _to_stored(document: dict[str, Any]) -> StoredReferral:
        payload = {
            key: value
            for key, value in document.items()
            if key not in {"_id", "idempotencyKey", "payloadFingerprint"}
        }
        return StoredReferral(
            record=ReferralRecord.model_validate(payload),
            payload_fingerprint=document["payloadFingerprint"],
        )

    async def find_by_idempotency_key(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        idempotency_key: str,
    ) -> StoredReferral | None:
        try:
            document = await self._collection.find_one(
                self._owner_key(
                    tenant_id=tenant_id,
                    subject_id=subject_id,
                    idempotency_key=idempotency_key,
                )
            )
        except PyMongoError as exc:
            raise DependencyUnavailableError("Referral data is temporarily unavailable") from exc
        return self._to_stored(document) if document is not None else None

    async def get_owned(
        self,
        *,
        referral_id: str,
        tenant_id: str,
        subject_id: str,
        session_id: str,
    ) -> ReferralRecord | None:
        """Read one referral only through its complete owner/session tuple."""
        try:
            document = await self._collection.find_one(
                {
                    "_id": referral_id,
                    "tenantId": tenant_id,
                    "subjectId": subject_id,
                    "sessionId": session_id,
                }
            )
        except PyMongoError as exc:
            raise DependencyUnavailableError("Referral data is temporarily unavailable") from exc
        return self._to_stored(document).record if document is not None else None

    async def insert(
        self,
        *,
        record: ReferralRecord,
        idempotency_key: str,
        payload_fingerprint: str,
    ) -> None:
        document = record.model_dump(mode="json", by_alias=True)
        for field_name, value in (
            ("consentedAt", record.consented_at),
            ("createdAt", record.created_at),
            ("updatedAt", record.updated_at),
            ("expiresAt", record.expires_at),
        ):
            document[field_name] = value.astimezone(timezone.utc)
        document["_id"] = record.referral_id
        document["idempotencyKey"] = idempotency_key
        document["payloadFingerprint"] = payload_fingerprint
        try:
            await self._collection.insert_one(document)
        except DuplicateKeyError as exc:
            raise IdempotencyConflictError("Referral idempotency or consent was already used") from exc
        except PyMongoError as exc:
            raise DependencyUnavailableError("Referral data is temporarily unavailable") from exc


__all__ = ["ReferralRepository"]