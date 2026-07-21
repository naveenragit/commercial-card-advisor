"""Principal-bound sessions and narrow browser channel capabilities."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Protocol


class SessionAuthorizationError(Exception):
    """Raised when a session or channel capability cannot be authorized."""


class SessionChannel(StrEnum):
    """Browser channels that may attach to a use-case session."""

    VOICE = "voice"
    PROJECTION = "projection"


class OrchestrationMode(StrEnum):
    """Supported browser voice orchestration modes."""

    SPEECH_CASCADE = "speech_cascade"
    VOICE_LIVE = "voice_live"


@dataclass(frozen=True, slots=True)
class Principal:
    """Authenticated owner of a use-case session."""

    tenant_id: str
    subject: str


def principal_from_claims(claims: Mapping[str, object]) -> Principal:
    """Build a session principal from validated Entra ID claims."""
    tenant_id = claims.get("tid")
    subject = claims.get("oid") or claims.get("sub")
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise SessionAuthorizationError("Authenticated principal is unavailable")
    if not isinstance(subject, str) or not subject.strip():
        raise SessionAuthorizationError("Authenticated principal is unavailable")
    return Principal(tenant_id=tenant_id, subject=subject)


def principal_from_easyauth_identity(identity: Mapping[str, object]) -> Principal:
    """Build a principal from the claims emitted by Azure App Service EasyAuth."""
    raw_claims = identity.get("claims")
    if not isinstance(raw_claims, list):
        raise SessionAuthorizationError("Authenticated principal is unavailable")

    claims: dict[str, object] = {}
    for item in raw_claims:
        if not isinstance(item, dict):
            continue
        claim_type = item.get("typ")
        claim_value = item.get("val")
        if isinstance(claim_type, str) and isinstance(claim_value, str):
            claims[claim_type] = claim_value

    tenant_id = claims.get("tid") or claims.get(
        "http://schemas.microsoft.com/identity/claims/tenantid"
    )
    subject = (
        claims.get("oid")
        or claims.get("sub")
        or claims.get("http://schemas.microsoft.com/identity/claims/objectidentifier")
        or claims.get("http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier")
    )
    return principal_from_claims({"tid": tenant_id, "oid": subject})


@dataclass(frozen=True, slots=True)
class SessionBinding:
    """Server-owned immutable identity and routing data for one session."""

    session_id: str
    tenant_id: str
    subject: str
    account_id: str
    scenario: str
    orchestration_mode: str
    created_at: int
    expires_at: int

    @property
    def principal(self) -> Principal:
        """Return the principal represented by this binding."""
        return Principal(tenant_id=self.tenant_id, subject=self.subject)


@dataclass(frozen=True, slots=True)
class CreatedSession:
    """New session and its independently scoped browser capabilities."""

    binding: SessionBinding
    voice_capability: str
    projection_capability: str


class SessionBindingStore(Protocol):
    """Storage contract required by ``SessionAuthority``."""

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        """Persist a binding for its remaining lifetime."""

    async def get(self, session_id: str) -> SessionBinding | None:
        """Read a binding by opaque session ID."""

    async def delete(self, session_id: str) -> bool:
        """Delete a binding by opaque session ID."""


class RedisSessionBindingStore:
    """Async adapter over the repository's process-level Redis manager."""

    _KEY_PREFIX = "midmarket-cards:session:"

    def __init__(self, redis_manager: object) -> None:
        self._redis = redis_manager

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        payload = json.dumps(asdict(binding), separators=(",", ":"), sort_keys=True)
        stored = await asyncio.to_thread(
            self._redis.set_value,
            self._key(binding.session_id),
            payload,
            ttl_seconds,
        )
        if not stored:
            raise RuntimeError("Session storage failed")

    async def get(self, session_id: str) -> SessionBinding | None:
        payload = await asyncio.to_thread(self._redis.get_value, self._key(session_id))
        if not payload:
            return None
        try:
            return SessionBinding(**json.loads(payload))
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            raise RuntimeError("Stored session binding is invalid") from exc

    async def delete(self, session_id: str) -> bool:
        deleted = await self._redis.delete_session_async(self._key(session_id))
        return deleted == 1

    @classmethod
    def _key(cls, session_id: str) -> str:
        return f"{cls._KEY_PREFIX}{session_id}"


class SessionAuthority:
    """Mint sessions and authorize short-lived, channel-specific capabilities."""

    _TOKEN_VERSION = 1
    SCENARIO = "midmarket_credit_cards"

    @property
    def scenario(self) -> str:
        """Return the scenario controlled by this authority."""
        return self.SCENARIO

    def __init__(
        self,
        store: SessionBindingStore,
        *,
        signing_key: str,
        allowed_origins: set[str] | frozenset[str],
        session_ttl_seconds: int = 3600,
        capability_ttl_seconds: int = 300,
    ) -> None:
        if len(signing_key.encode("utf-8")) < 32:
            raise ValueError("Session capability signing key must be at least 32 bytes")
        if session_ttl_seconds <= 0 or capability_ttl_seconds <= 0:
            raise ValueError("Session and capability lifetimes must be positive")
        if capability_ttl_seconds > session_ttl_seconds:
            raise ValueError("Capability lifetime cannot exceed session lifetime")

        normalized_origins = {origin.rstrip("/") for origin in allowed_origins if origin}
        if not normalized_origins:
            raise ValueError("At least one exact browser origin is required")

        self._store = store
        self._signing_key = signing_key.encode("utf-8")
        self._allowed_origins = frozenset(normalized_origins)
        self._session_ttl_seconds = session_ttl_seconds
        self._capability_ttl_seconds = capability_ttl_seconds

    async def create_session(
        self,
        principal: Principal,
        *,
        account_id: str,
        orchestration_mode: OrchestrationMode,
        now: int | None = None,
    ) -> CreatedSession:
        """Create an opaque owner-bound session and channel capabilities."""
        if not principal.tenant_id.strip() or not principal.subject.strip():
            raise SessionAuthorizationError("Authenticated principal is unavailable")
        if not account_id.strip():
            raise ValueError("Account ID is required")

        issued_at = int(time.time()) if now is None else now
        binding = SessionBinding(
            session_id=str(uuid.uuid4()),
            tenant_id=principal.tenant_id,
            subject=principal.subject,
            account_id=account_id,
            scenario=self.SCENARIO,
            orchestration_mode=orchestration_mode.value,
            created_at=issued_at,
            expires_at=issued_at + self._session_ttl_seconds,
        )
        await self._store.set(binding, ttl_seconds=self._session_ttl_seconds)

        return CreatedSession(
            binding=binding,
            voice_capability=self._issue_capability(
                binding, SessionChannel.VOICE, issued_at=issued_at
            ),
            projection_capability=self._issue_capability(
                binding, SessionChannel.PROJECTION, issued_at=issued_at
            ),
        )

    async def authorize(
        self,
        capability: str,
        *,
        channel: SessionChannel,
        origin: str | None,
        principal: Principal | None = None,
        now: int | None = None,
    ) -> SessionBinding:
        """Authorize a channel before any account, recommendation, or event read."""
        checked_at = int(time.time()) if now is None else now
        claims = self._decode_capability(capability)
        self._validate_origin(origin)

        if claims.get("channel") != channel.value:
            raise SessionAuthorizationError("Channel capability is invalid")
        if not isinstance(claims.get("expiresAt"), int) or claims["expiresAt"] <= checked_at:
            raise SessionAuthorizationError("Channel capability is invalid")

        session_id = claims.get("sessionId")
        if not isinstance(session_id, str):
            raise SessionAuthorizationError("Channel capability is invalid")

        binding = await self._store.get(session_id)
        if binding is None or binding.expires_at <= checked_at:
            raise SessionAuthorizationError("Session is unavailable")
        if binding.scenario != self.SCENARIO:
            raise SessionAuthorizationError("Session is unavailable")
        if not hmac.compare_digest(
            str(claims.get("ownerBinding", "")), self._owner_binding(binding)
        ):
            raise SessionAuthorizationError("Session is unavailable")
        if principal is not None and principal != binding.principal:
            raise SessionAuthorizationError("Session is unavailable")

        return binding

    async def manages_session(self, session_id: str) -> bool:
        """Return whether a session ID belongs to this authority's namespace."""
        try:
            binding = await self._store.get(session_id)
        except RuntimeError as exc:
            raise SessionAuthorizationError("Session is unavailable") from exc
        return binding is not None and binding.scenario == self.SCENARIO

    async def resolve_internal_session(
        self,
        session_id: str,
        *,
        now: int | None = None,
    ) -> SessionBinding:
        """Resolve a session referenced by trusted server-side correlation data."""
        if not session_id.strip():
            raise SessionAuthorizationError("Session is unavailable")
        checked_at = int(time.time()) if now is None else now
        try:
            binding = await self._store.get(session_id)
        except RuntimeError as exc:
            raise SessionAuthorizationError("Session is unavailable") from exc
        if binding is None or binding.expires_at <= checked_at or binding.scenario != self.SCENARIO:
            raise SessionAuthorizationError("Session is unavailable")
        return binding

    async def authorize_session(
        self,
        session_id: str,
        *,
        principal: Principal,
        now: int | None = None,
    ) -> SessionBinding:
        """Authorize an owner-bound REST session before business repository access."""
        if not session_id.strip():
            raise SessionAuthorizationError("Session is unavailable")
        checked_at = int(time.time()) if now is None else now
        try:
            binding = await self._store.get(session_id)
        except RuntimeError as exc:
            raise SessionAuthorizationError("Session is unavailable") from exc
        if (
            binding is None
            or binding.expires_at <= checked_at
            or binding.scenario != self.SCENARIO
            or binding.principal != principal
        ):
            raise SessionAuthorizationError("Session is unavailable")
        return binding

    async def refresh_capabilities(
        self,
        session_id: str,
        *,
        principal: Principal,
        now: int | None = None,
    ) -> CreatedSession:
        """Issue new channel capabilities for an existing owner-bound session."""
        issued_at = int(time.time()) if now is None else now
        binding = await self.authorize_session(
            session_id,
            principal=principal,
            now=issued_at,
        )
        return CreatedSession(
            binding=binding,
            voice_capability=self._issue_capability(
                binding,
                SessionChannel.VOICE,
                issued_at=issued_at,
            ),
            projection_capability=self._issue_capability(
                binding,
                SessionChannel.PROJECTION,
                issued_at=issued_at,
            ),
        )

    async def end_session(
        self,
        session_id: str,
        *,
        principal: Principal,
    ) -> SessionBinding:
        """Revoke one active owner-bound session."""
        binding = await self.authorize_session(session_id, principal=principal)
        if not await self._store.delete(session_id):
            raise RuntimeError("Session storage failed")
        return binding

    def _issue_capability(
        self,
        binding: SessionBinding,
        channel: SessionChannel,
        *,
        issued_at: int,
    ) -> str:
        header = {"algorithm": "HS256", "type": "MMC", "version": self._TOKEN_VERSION}
        payload = {
            "channel": channel.value,
            "expiresAt": issued_at + self._capability_ttl_seconds,
            "issuedAt": issued_at,
            "nonce": uuid.uuid4().hex,
            "ownerBinding": self._owner_binding(binding),
            "sessionId": binding.session_id,
        }
        encoded_header = self._encode_json(header)
        encoded_payload = self._encode_json(payload)
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        signature = hmac.new(self._signing_key, signing_input, hashlib.sha256).digest()
        return f"{encoded_header}.{encoded_payload}.{self._encode_bytes(signature)}"

    def _decode_capability(self, capability: str) -> dict[str, object]:
        try:
            encoded_header, encoded_payload, encoded_signature = capability.split(".")
            signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
            expected_signature = hmac.new(self._signing_key, signing_input, hashlib.sha256).digest()
            supplied_signature = self._decode_bytes(encoded_signature)
            if not hmac.compare_digest(expected_signature, supplied_signature):
                raise SessionAuthorizationError("Channel capability is invalid")

            header = json.loads(self._decode_bytes(encoded_header))
            payload = json.loads(self._decode_bytes(encoded_payload))
        except SessionAuthorizationError:
            raise
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise SessionAuthorizationError("Channel capability is invalid") from exc

        if header != {
            "algorithm": "HS256",
            "type": "MMC",
            "version": self._TOKEN_VERSION,
        }:
            raise SessionAuthorizationError("Channel capability is invalid")
        if not isinstance(payload, dict):
            raise SessionAuthorizationError("Channel capability is invalid")
        return payload

    def _owner_binding(self, binding: SessionBinding) -> str:
        owner = "\0".join(
            (
                binding.tenant_id,
                binding.subject,
                binding.account_id,
                binding.scenario,
                binding.orchestration_mode,
            )
        ).encode("utf-8")
        return hmac.new(self._signing_key, owner, hashlib.sha256).hexdigest()

    def _validate_origin(self, origin: str | None) -> None:
        if origin is None or origin.rstrip("/") not in self._allowed_origins:
            raise SessionAuthorizationError("Browser origin is not allowed")

    @staticmethod
    def _encode_json(value: dict[str, object]) -> str:
        return SessionAuthority._encode_bytes(
            json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )

    @staticmethod
    def _encode_bytes(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

    @staticmethod
    def _decode_bytes(value: str) -> bytes:
        padding = "=" * (-len(value) % 4)
        decoded = base64.b64decode(value + padding, altchars=b"-_", validate=True)
        if SessionAuthority._encode_bytes(decoded) != value:
            raise ValueError("Base64URL value is not canonical")
        return decoded
