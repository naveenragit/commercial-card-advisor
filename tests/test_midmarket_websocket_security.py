from __future__ import annotations

from types import SimpleNamespace
from apps.artagent.usecases.midmarket_credit_cards.backend.proxy_security import (
    ProxyAssertionAuthority,
)

import pytest

from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    Principal,
    SessionAuthorizationError,
    SessionAuthority,
    SessionBinding,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.websocket_security import (
    authorize_voice_websocket,
)


class FakeBindingStore:
    def __init__(self) -> None:
        self.bindings: dict[str, SessionBinding] = {}

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        assert ttl_seconds > 0
        self.bindings[binding.session_id] = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        return self.bindings.get(session_id)


def fake_websocket(authority: SessionAuthority, *, subject: str = "user-a") -> object:
    proxy_authority = ProxyAssertionAuthority("phase-zero-test-signing-key-32-bytes-minimum")
    return SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                midmarket_cards_session_authority=authority,
                midmarket_cards_proxy_assertion_authority=proxy_authority,
            )
        ),
        headers={
            "origin": "https://cards.example.test",
            ProxyAssertionAuthority.HEADER_NAME: proxy_authority.issue(
                Principal(tenant_id="tenant-a", subject=subject)
            ),
        },
    )


@pytest.fixture
def authority() -> SessionAuthority:
    return SessionAuthority(
        FakeBindingStore(),
        signing_key="phase-zero-test-signing-key-32-bytes-minimum",
        allowed_origins={"https://cards.example.test"},
    )


@pytest.mark.asyncio
async def test_voice_websocket_uses_only_server_bound_routing(
    authority: SessionAuthority,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
    )

    binding = await authorize_voice_websocket(
        fake_websocket(authority),
        requested_session_id=created.binding.session_id,
        requested_scenario="midmarket_credit_cards",
        capability=created.voice_capability,
    )

    assert binding == created.binding


@pytest.mark.asyncio
async def test_managed_session_cannot_bypass_auth_by_omitting_scenario(
    authority: SessionAuthority,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE,
    )

    with pytest.raises(SessionAuthorizationError):
        await authorize_voice_websocket(
            fake_websocket(authority),
            requested_session_id=created.binding.session_id,
            requested_scenario=None,
            capability=None,
        )


@pytest.mark.asyncio
async def test_voice_websocket_rejects_cross_owner_and_mismatched_session(
    authority: SessionAuthority,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
    )

    with pytest.raises(SessionAuthorizationError):
        await authorize_voice_websocket(
            fake_websocket(authority, subject="user-b"),
            requested_session_id=created.binding.session_id,
            requested_scenario="midmarket_credit_cards",
            capability=created.voice_capability,
        )
    with pytest.raises(SessionAuthorizationError):
        await authorize_voice_websocket(
            fake_websocket(authority),
            requested_session_id="another-session",
            requested_scenario="midmarket_credit_cards",
            capability=created.voice_capability,
        )


@pytest.mark.asyncio
async def test_unrelated_voice_session_is_not_claimed(
    authority: SessionAuthority,
) -> None:
    binding = await authorize_voice_websocket(
        fake_websocket(authority),
        requested_session_id="legacy-session",
        requested_scenario="banking",
        capability=None,
    )

    assert binding is None


@pytest.mark.asyncio
async def test_managed_voice_session_rejects_raw_easyauth_header(
    authority: SessionAuthority,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
    )
    websocket = fake_websocket(authority)
    websocket.headers.pop(ProxyAssertionAuthority.HEADER_NAME)
    websocket.headers["x-ms-client-principal"] = "browser-spoofable"

    with pytest.raises(SessionAuthorizationError):
        await authorize_voice_websocket(
            websocket,
            requested_session_id=created.binding.session_id,
            requested_scenario="midmarket_credit_cards",
            capability=created.voice_capability,
        )