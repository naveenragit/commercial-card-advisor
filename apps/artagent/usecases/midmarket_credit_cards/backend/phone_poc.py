"""Fixed synthetic identity binding for the explicit phone POC profile."""

from __future__ import annotations

from apps.artagent.backend.registries.toolstore import ToolExecutionContext

PHONE_POC_TENANT_ID = "tenant_demo"
PHONE_POC_SUBJECT_ID = "owner_alder"
PHONE_POC_ACCOUNT_ID = "account_alder_grove"


def build_phone_poc_tool_context(
    *,
    enabled: bool,
    transport: str,
    session_id: str,
    call_connection_id: str | None,
    repositories: object | None,
    managed_context: ToolExecutionContext | None = None,
) -> ToolExecutionContext | None:
    """Prefer a managed session, then build the fixed fallback for an enabled ACS call."""
    if managed_context is not None:
        return managed_context
    if not enabled or transport != "acs":
        return None
    if repositories is None:
        raise RuntimeError("Mid-market cards phone POC resources are unavailable")

    return ToolExecutionContext(
        tenant_id=PHONE_POC_TENANT_ID,
        subject=PHONE_POC_SUBJECT_ID,
        session_id=session_id,
        account_id=PHONE_POC_ACCOUNT_ID,
        correlation_id=call_connection_id or session_id,
        orchestration_mode="speech_cascade",
        repositories=repositories,
    )


__all__ = ["build_phone_poc_tool_context"]