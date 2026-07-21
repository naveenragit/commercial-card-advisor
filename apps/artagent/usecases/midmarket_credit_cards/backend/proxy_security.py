"""Short-lived principal assertions minted only by the authenticated frontend proxy."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid
from typing import Mapping

from .session_security import Principal, SessionAuthorizationError, principal_from_claims


class ProxyAssertionAuthority:
    """Mint and verify audience-bound principal assertions for the trusted proxy hop."""

    HEADER_NAME = "x-midmarket-cards-principal"
    AUDIENCE = "midmarket-cards-backend"
    _TOKEN_HEADER = {"algorithm": "HS256", "type": "MMP", "version": 1}

    def __init__(self, signing_key: str, *, ttl_seconds: int = 30) -> None:
        if len(signing_key.encode("utf-8")) < 32:
            raise ValueError("Proxy assertion signing key must be at least 32 bytes")
        if ttl_seconds <= 0 or ttl_seconds > 60:
            raise ValueError("Proxy assertion lifetime must be between 1 and 60 seconds")
        self._signing_key = signing_key.encode("utf-8")
        self._ttl_seconds = ttl_seconds

    def issue(self, principal: Principal, *, now: int | None = None) -> str:
        """Mint a short-lived assertion for the authenticated EasyAuth principal."""
        issued_at = int(time.time()) if now is None else now
        payload = {
            "aud": self.AUDIENCE,
            "exp": issued_at + self._ttl_seconds,
            "iat": issued_at,
            "nonce": uuid.uuid4().hex,
            "oid": principal.subject,
            "tid": principal.tenant_id,
        }
        encoded_header = self._encode_json(self._TOKEN_HEADER)
        encoded_payload = self._encode_json(payload)
        signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
        signature = hmac.new(self._signing_key, signing_input, hashlib.sha256).digest()
        return f"{encoded_header}.{encoded_payload}.{self._encode_bytes(signature)}"

    def verify(self, assertion: str | None, *, now: int | None = None) -> Principal:
        """Verify one proxy assertion and return its bounded principal."""
        if not assertion or len(assertion) > 4096:
            raise SessionAuthorizationError("Authenticated principal is unavailable")
        checked_at = int(time.time()) if now is None else now
        try:
            encoded_header, encoded_payload, encoded_signature = assertion.split(".")
            signing_input = f"{encoded_header}.{encoded_payload}".encode("ascii")
            expected_signature = hmac.new(
                self._signing_key,
                signing_input,
                hashlib.sha256,
            ).digest()
            supplied_signature = self._decode_bytes(encoded_signature)
            if not hmac.compare_digest(expected_signature, supplied_signature):
                raise SessionAuthorizationError("Authenticated principal is unavailable")
            header = json.loads(self._decode_bytes(encoded_header))
            payload = json.loads(self._decode_bytes(encoded_payload))
        except SessionAuthorizationError:
            raise
        except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise SessionAuthorizationError("Authenticated principal is unavailable") from exc

        if header != self._TOKEN_HEADER or not isinstance(payload, dict):
            raise SessionAuthorizationError("Authenticated principal is unavailable")
        if set(payload) != {"aud", "exp", "iat", "nonce", "oid", "tid"}:
            raise SessionAuthorizationError("Authenticated principal is unavailable")
        issued_at = payload.get("iat")
        expires_at = payload.get("exp")
        nonce = payload.get("nonce")
        if (
            payload.get("aud") != self.AUDIENCE
            or not isinstance(issued_at, int)
            or not isinstance(expires_at, int)
            or issued_at > checked_at + 5
            or expires_at <= checked_at
            or expires_at - issued_at != self._ttl_seconds
            or not isinstance(nonce, str)
            or len(nonce) != 32
        ):
            raise SessionAuthorizationError("Authenticated principal is unavailable")
        return principal_from_claims(payload)

    @staticmethod
    def _encode_json(value: Mapping[str, object]) -> str:
        return ProxyAssertionAuthority._encode_bytes(
            json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )

    @staticmethod
    def _encode_bytes(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

    @staticmethod
    def _decode_bytes(value: str) -> bytes:
        padding = "=" * (-len(value) % 4)
        decoded = base64.b64decode(value + padding, altchars=b"-_", validate=True)
        if ProxyAssertionAuthority._encode_bytes(decoded) != value:
            raise ValueError("Base64URL value is not canonical")
        return decoded