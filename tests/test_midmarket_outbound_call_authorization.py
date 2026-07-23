from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from apps.artagent.backend.api.v1.endpoints.calls import (
    _authorize_managed_session_correlation,
    _bind_voicelive_warmup_to_call,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.proxy_security import (
    ProxyAssertionAuthority,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    Principal,
    SessionAuthority,
    SessionBinding,
)


class FakeBindingStore:
    def __init__(self, binding: SessionBinding | None) -> None:
        self.binding = binding

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        del ttl_seconds
        self.binding = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        if self.binding is not None and self.binding.session_id == session_id:
            return self.binding
        return None


def request_for(
    binding: SessionBinding,
    principal: Principal | None,
) -> SimpleNamespace:
    signing_key = "s" * 32
    verifier = ProxyAssertionAuthority(signing_key)
    headers = {}
    if principal is not None:
        headers[ProxyAssertionAuthority.HEADER_NAME] = verifier.issue(principal)
    return SimpleNamespace(
        headers=headers,
        app=SimpleNamespace(
            state=SimpleNamespace(
                midmarket_cards_session_authority=SessionAuthority(
                    FakeBindingStore(binding),
                    signing_key=signing_key,
                    allowed_origins={"https://cards.example.test"},
                ),
                midmarket_cards_proxy_assertion_authority=verifier,
            )
        ),
    )


@pytest.fixture
def binding() -> SessionBinding:
    now = int(time.time())
    return SessionBinding(
        session_id="managed-session-1",
        tenant_id="tenant-1",
        subject="operator-1",
        account_id="account-1",
        scenario=SessionAuthority.SCENARIO,
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE.value,
        created_at=now,
        expires_at=now + 600,
    )


@pytest.mark.asyncio
async def test_managed_outbound_call_correlation_requires_session_owner(
    binding: SessionBinding,
) -> None:
    request = request_for(binding, binding.principal)

    await _authorize_managed_session_correlation(request, binding.session_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "principal",
    [None, Principal(tenant_id="tenant-1", subject="other-operator")],
)
async def test_managed_outbound_call_correlation_rejects_missing_or_wrong_owner(
    binding: SessionBinding,
    principal: Principal | None,
) -> None:
    request = request_for(binding, principal)

    with pytest.raises(HTTPException) as exc_info:
        await _authorize_managed_session_correlation(request, binding.session_id)

    assert exc_info.value.status_code == 403


@pytest.mark.asyncio
async def test_unmanaged_call_correlation_preserves_generic_call_behavior(
    binding: SessionBinding,
) -> None:
    request = request_for(binding, None)

    await _authorize_managed_session_correlation(request, "legacy-session")


@pytest.mark.asyncio
async def test_outbound_call_promotes_page_warmup_without_starting_another(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.artagent.backend.voice.voicelive import handler as voicelive_handler

    promote = AsyncMock(return_value=True)
    start = Mock()
    monkeypatch.setattr(voicelive_handler, "promote_voicelive_session_warmup", promote)
    monkeypatch.setattr(voicelive_handler, "start_voicelive_call_warmup", start)
    app_state = SimpleNamespace()

    await _bind_voicelive_warmup_to_call(
        app_state,
        call_connection_id="call-1",
        session_id="session-1",
        scenario_name="midmarket_credit_cards",
        user_email=None,
    )

    promote.assert_awaited_once_with(
        app_state,
        session_id="session-1",
        call_connection_id="call-1",
    )
    start.assert_not_called()


@pytest.mark.asyncio
async def test_outbound_call_starts_fallback_when_page_warmup_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from apps.artagent.backend.voice.voicelive import handler as voicelive_handler

    promote = AsyncMock(return_value=False)
    start = Mock()
    monkeypatch.setattr(voicelive_handler, "promote_voicelive_session_warmup", promote)
    monkeypatch.setattr(voicelive_handler, "start_voicelive_call_warmup", start)
    app_state = SimpleNamespace()

    await _bind_voicelive_warmup_to_call(
        app_state,
        call_connection_id="call-2",
        session_id="session-2",
        scenario_name="midmarket_credit_cards",
        user_email=None,
    )

    start.assert_called_once_with(
        app_state,
        call_connection_id="call-2",
        session_id="session-2",
        scenario_name="midmarket_credit_cards",
        user_email=None,
    )
