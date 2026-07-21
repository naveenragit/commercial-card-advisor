"""Authorization boundary for commercial-card browser voice attachments."""

from __future__ import annotations

from typing import Protocol

from .proxy_security import ProxyAssertionAuthority
from .session_security import (
    SessionAuthorizationError,
    SessionAuthority,
    SessionBinding,
    SessionChannel,
)


class VoiceWebSocket(Protocol):
    """WebSocket attributes used before accepting a browser connection."""

    app: object
    headers: object


async def authorize_voice_websocket(
    websocket: VoiceWebSocket,
    *,
    requested_session_id: str | None,
    requested_scenario: str | None,
    capability: str | None,
) -> SessionBinding | None:
    """Authorize a managed session or return ``None`` for an unrelated voice session."""
    app_state = getattr(websocket.app, "state", None)
    authority = getattr(app_state, "midmarket_cards_session_authority", None)
    requests_commercial_cards = requested_scenario == SessionAuthority.SCENARIO

    if not isinstance(authority, SessionAuthority):
        if requests_commercial_cards:
            raise SessionAuthorizationError("Session is unavailable")
        return None

    manages_requested_session = bool(
        requested_session_id and await authority.manages_session(requested_session_id)
    )
    if not requests_commercial_cards and not manages_requested_session:
        return None
    if not capability:
        raise SessionAuthorizationError("Channel capability is invalid")

    try:
        verifier = getattr(app_state, "midmarket_cards_proxy_assertion_authority", None)
        if not isinstance(verifier, ProxyAssertionAuthority):
            raise SessionAuthorizationError("Session is unavailable")
        principal = verifier.verify(
            websocket.headers.get(ProxyAssertionAuthority.HEADER_NAME),  # type: ignore[union-attr]
        )
        binding = await authority.authorize(
            capability,
            channel=SessionChannel.VOICE,
            origin=websocket.headers.get("origin"),  # type: ignore[union-attr]
            principal=principal,
        )
    except Exception as exc:
        if isinstance(exc, SessionAuthorizationError):
            raise
        raise SessionAuthorizationError("Session is unavailable") from exc

    if requested_session_id is not None and requested_session_id != binding.session_id:
        raise SessionAuthorizationError("Session is unavailable")
    return binding