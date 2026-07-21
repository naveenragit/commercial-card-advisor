from __future__ import annotations

import pytest

from apps.artagent.backend.registries.toolstore.registry import (
    ToolExecutionContext,
    execute_tool,
    initialize_tools,
    register_tool,
    reset_registry,
)


@pytest.fixture(autouse=True)
def clean_registry() -> None:
    reset_registry()
    yield
    reset_registry()


def _register(name: str, executor: object) -> None:
    register_tool(
        name,
        {"name": name, "description": "test", "parameters": {"type": "object"}},
        executor,  # type: ignore[arg-type]
    )


def _context() -> ToolExecutionContext:
    return ToolExecutionContext(
        tenant_id="tenant-authorized",
        subject="subject-authorized",
        session_id="session-authorized",
        account_id="account-authorized",
        correlation_id="correlation-authorized",
        orchestration_mode="voice_live",
    )


@pytest.mark.asyncio
async def test_context_aware_tool_receives_server_context_separately() -> None:
    async def executor(
        args: dict[str, object], *, context: ToolExecutionContext
    ) -> dict[str, object]:
        return {
            "success": True,
            "model_account_id": args["account_id"],
            "trusted_account_id": context.account_id,
        }

    _register("context_aware", executor)

    result = await execute_tool(
        "context_aware",
        {"account_id": "account-forged"},
        context=_context(),
    )

    assert result == {
        "success": True,
        "model_account_id": "account-forged",
        "trusted_account_id": "account-authorized",
    }


@pytest.mark.asyncio
async def test_context_aware_tool_fails_closed_without_server_context() -> None:
    async def executor(
        args: dict[str, object], *, context: ToolExecutionContext
    ) -> dict[str, object]:
        return {"success": True, "account_id": context.account_id, **args}

    _register("context_required", executor)

    result = await execute_tool("context_required", {})

    assert result["success"] is False
    assert result["error"] == "Trusted tool execution context is required"


@pytest.mark.asyncio
async def test_legacy_tool_signature_is_unchanged() -> None:
    async def executor(args: dict[str, object]) -> dict[str, object]:
        return {"success": True, **args}

    _register("legacy", executor)

    result = await execute_tool("legacy", {"value": "unchanged"}, context=_context())

    assert result == {"success": True, "value": "unchanged"}


def test_use_case_initialization_rejects_foreign_tool_owner() -> None:
    async def executor(args: dict[str, object]) -> dict[str, object]:
        return {"success": True, **args}

    _register("midmarket_card_account_get", executor)

    with pytest.raises(
        ValueError,
        match="declares duplicate tools: \\['midmarket_card_account_get'\\]",
    ):
        initialize_tools()