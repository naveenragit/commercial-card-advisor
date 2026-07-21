from __future__ import annotations

import pytest

from apps.artagent.backend.registries.toolstore import ToolExecutionContext
from apps.artagent.usecases.midmarket_credit_cards.backend.phone_poc import (
    build_phone_poc_tool_context,
)


def test_phone_poc_context_binds_the_allowlisted_synthetic_account() -> None:
    repositories = object()

    context = build_phone_poc_tool_context(
        enabled=True,
        transport="acs",
        session_id="phone-session",
        call_connection_id="call-123",
        repositories=repositories,
    )

    assert context is not None
    assert context.tenant_id == "tenant_demo"
    assert context.subject == "owner_alder"
    assert context.account_id == "account_alder_grove"
    assert context.session_id == "phone-session"
    assert context.correlation_id == "call-123"
    assert context.orchestration_mode == "speech_cascade"
    assert context.repositories is repositories


@pytest.mark.parametrize(
    ("enabled", "transport"),
    [(False, "acs"), (True, "browser")],
)
def test_phone_poc_context_requires_explicit_acs_profile(
    enabled: bool,
    transport: str,
) -> None:
    context = build_phone_poc_tool_context(
        enabled=enabled,
        transport=transport,
        session_id="phone-session",
        call_connection_id="call-123",
        repositories=object(),
    )

    assert context is None


def test_phone_poc_context_fails_closed_without_runtime_resources() -> None:
    with pytest.raises(RuntimeError, match="phone POC resources are unavailable"):
        build_phone_poc_tool_context(
            enabled=True,
            transport="acs",
            session_id="phone-session",
            call_connection_id="call-123",
            repositories=None,
        )


def test_managed_outbound_context_wins_over_fixed_phone_poc_fallback() -> None:
    managed = ToolExecutionContext(
        tenant_id="browser_tenant",
        subject="browser_subject",
        session_id="browser_session",
        account_id="account_lantern_peak",
        correlation_id="browser_session",
        orchestration_mode="speech_cascade",
        repositories=object(),
    )

    context = build_phone_poc_tool_context(
        enabled=True,
        transport="acs",
        session_id="media_session",
        call_connection_id="call-123",
        repositories=object(),
        managed_context=managed,
    )

    assert context is managed