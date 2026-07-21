"""
Tool Registry Core
==================

Central registry for all agent tools, including local tools and MCP server tools.
Self-contained - does not reference legacy vlagent/artagent structures.

Usage:
    from apps.artagent.backend.registries.toolstore.registry import (
        register_tool,
        get_tools_for_agent,
        execute_tool,
        initialize_tools,
    )
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, TypeAlias

from pydantic import BaseModel
from utils.ml_logging import get_logger

logger = get_logger("agents.tools.registry")

# Type aliases
ToolExecutor: TypeAlias = Callable[..., Any]
AsyncToolExecutor: TypeAlias = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


class ToolSource(str, Enum):
    """Source of a tool registration."""

    LOCAL = "local"  # Registered in-process
    MCP = "mcp"  # From an MCP server


@dataclass
class ToolDefinition:
    """Complete tool definition with schema and executor."""

    name: str
    schema: dict[str, Any]
    executor: ToolExecutor
    is_handoff: bool = False
    description: str = ""
    tags: set[str] = field(default_factory=set)
    source: ToolSource = ToolSource.LOCAL
    mcp_server: str | None = None  # Server name if source is MCP
    mcp_transport: str | None = (
        None  # Transport/protocol if source is MCP (streamable-http/sse/stdio)
    )


@dataclass(frozen=True, slots=True)
class ToolExecutionContext:
    """Server-owned identity and lifecycle data for one tool execution."""

    tenant_id: str
    subject: str
    session_id: str
    account_id: str
    correlation_id: str
    orchestration_mode: str
    repositories: object | None = None
    projection: object | None = None
    turn_id: str | None = None
    cancellation: asyncio.Event | None = None


# ═══════════════════════════════════════════════════════════════════════════════
# REGISTRY STATE
# ═══════════════════════════════════════════════════════════════════════════════

_TOOL_DEFINITIONS: dict[str, ToolDefinition] = {}
_INITIALIZED: bool = False


def register_tool(
    name: str,
    schema: dict[str, Any],
    executor: ToolExecutor,
    *,
    is_handoff: bool = False,
    tags: set[str] | None = None,
    override: bool = False,
    source: ToolSource = ToolSource.LOCAL,
    mcp_server: str | None = None,
    mcp_transport: str | None = None,
) -> None:
    """
    Register a tool with schema and executor.

    :param name: Unique tool name
    :param schema: OpenAI-compatible function schema
    :param executor: Callable implementation (sync or async)
    :param is_handoff: True if tool triggers agent handoff
    :param tags: Optional categorization tags (e.g., {'banking', 'auth'})
    :param override: If True, allow overriding existing registration
    :param source: Tool source (LOCAL or MCP)
    :param mcp_server: MCP server name if source is MCP
    :param mcp_transport: MCP transport/protocol if source is MCP (streamable-http/sse/stdio)
    """
    if name in _TOOL_DEFINITIONS and not override:
        logger.debug("Tool '%s' already registered, skipping", name)
        return

    _TOOL_DEFINITIONS[name] = ToolDefinition(
        name=name,
        schema=schema,
        executor=executor,
        is_handoff=is_handoff,
        description=schema.get("description", ""),
        tags=tags or set(),
        source=source,
        mcp_server=mcp_server,
        mcp_transport=mcp_transport,
    )
    logger.debug("Registered tool: %s (handoff=%s, source=%s)", name, is_handoff, source.value)


def get_tool_schema(name: str) -> dict[str, Any] | None:
    """Get the schema for a registered tool."""
    defn = _TOOL_DEFINITIONS.get(name)
    return defn.schema if defn else None


def get_tool_executor(name: str) -> ToolExecutor | None:
    """Get the executor for a registered tool."""
    defn = _TOOL_DEFINITIONS.get(name)
    return defn.executor if defn else None


def get_tool_definition(name: str) -> ToolDefinition | None:
    """Get the complete definition for a tool."""
    return _TOOL_DEFINITIONS.get(name)


def is_handoff_tool(name: str) -> bool:
    """Check if a tool triggers agent handoff."""
    defn = _TOOL_DEFINITIONS.get(name)
    return defn.is_handoff if defn else False


def list_tools(*, tags: set[str] | None = None, handoffs_only: bool = False) -> list[str]:
    """
    List registered tool names with optional filtering.

    :param tags: Only return tools with ALL specified tags
    :param handoffs_only: Only return handoff tools
    """
    result = []
    for name, defn in _TOOL_DEFINITIONS.items():
        if handoffs_only and not defn.is_handoff:
            continue
        if tags and not tags.issubset(defn.tags):
            continue
        result.append(name)
    return result


# ═══════════════════════════════════════════════════════════════════════════════
# MCP TOOL REGISTRATION
# ═══════════════════════════════════════════════════════════════════════════════


def register_mcp_tool(
    name: str,
    schema: dict[str, Any],
    mcp_server: str,
    executor: ToolExecutor,
    *,
    tags: set[str] | None = None,
    override: bool = False,
    mcp_transport: str | None = None,
) -> None:
    """
    Register a tool from an MCP server.

    :param name: Tool name (should be prefixed with server name, e.g., "cardapi_lookup")
    :param schema: OpenAI-compatible function schema
    :param mcp_server: Name of the MCP server providing this tool
    :param mcp_transport: MCP transport/protocol (streamable-http/sse/stdio)
    :param executor: Async function that proxies to the MCP server
    :param tags: Optional categorization tags
    :param override: If True, allow overriding existing registration
    """
    register_tool(
        name=name,
        schema=schema,
        executor=executor,
        is_handoff=False,
        tags=tags or {"mcp", mcp_server},
        override=override,
        source=ToolSource.MCP,
        mcp_server=mcp_server,
        mcp_transport=mcp_transport,
    )


def unregister_mcp_tools(mcp_server: str | None = None) -> int:
    """
    Unregister MCP tools from the registry.

    :param mcp_server: Specific server to unregister tools for, or None for all MCP tools
    :return: Number of tools unregistered
    """
    to_remove = []
    for name, defn in _TOOL_DEFINITIONS.items():
        if defn.source == ToolSource.MCP:
            if mcp_server is None or defn.mcp_server == mcp_server:
                to_remove.append(name)

    for name in to_remove:
        del _TOOL_DEFINITIONS[name]
        logger.debug("Unregistered MCP tool: %s", name)

    if to_remove:
        logger.info(
            "Unregistered %d MCP tool(s) for server: %s",
            len(to_remove),
            mcp_server or "all",
        )
    return len(to_remove)


def list_mcp_tools(mcp_server: str | None = None) -> list[str]:
    """
    List registered MCP tool names.

    :param mcp_server: Filter by specific server, or None for all MCP tools
    :return: List of MCP tool names
    """
    result = []
    for name, defn in _TOOL_DEFINITIONS.items():
        if defn.source == ToolSource.MCP:
            if mcp_server is None or defn.mcp_server == mcp_server:
                result.append(name)
    return result


def get_tool_source(name: str) -> ToolSource | None:
    """Get the source of a registered tool."""
    defn = _TOOL_DEFINITIONS.get(name)
    return defn.source if defn else None


def is_mcp_tool(name: str) -> bool:
    """Check if a tool is from an MCP server."""
    defn = _TOOL_DEFINITIONS.get(name)
    return defn is not None and defn.source == ToolSource.MCP


def get_tools_for_agent(tool_names: list[str]) -> list[dict[str, Any]]:
    """
    Build OpenAI-compatible tool list for specified tools.

    :param tool_names: List of tool names to include
    :return: List of {"type": "function", "function": schema} dicts
    """
    tools = []
    for name in tool_names:
        defn = _TOOL_DEFINITIONS.get(name)
        if defn:
            tools.append({"type": "function", "function": defn.schema})
        else:
            logger.warning("Tool '%s' not found in registry", name)
    return tools


# ═══════════════════════════════════════════════════════════════════════════════
# EXECUTION HELPERS
# ═══════════════════════════════════════════════════════════════════════════════


def _prepare_args(
    fn: Callable[..., Any],
    raw_args: dict[str, Any],
    context: ToolExecutionContext | None,
) -> tuple[list[Any], dict[str, Any]]:
    """Coerce dict arguments into the tool's declared signature."""
    signature = inspect.signature(fn)
    params = list(signature.parameters.values())

    if not params:
        return [], {}

    context_param = signature.parameters.get("context")
    model_params = [param for param in params if param.name != "context"]

    if context_param is not None and context is None:
        raise ValueError("Trusted tool execution context is required")

    if len(model_params) == 1:
        param = model_params[0]
        annotation = param.annotation
        if annotation is not inspect._empty and inspect.isclass(annotation):
            try:
                if issubclass(annotation, BaseModel):
                    positional = [annotation(**raw_args)]
                    return positional, {"context": context} if context_param else {}
            except TypeError:
                pass
        return [raw_args], {"context": context} if context_param else {}

    keyword = dict(raw_args)
    if context_param is not None:
        keyword["context"] = context
    return [], keyword


async def execute_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    context: ToolExecutionContext | None = None,
) -> dict[str, Any]:
    """
    Execute a registered tool with the given arguments.

    Handles both sync and async executors.
    """
    defn = _TOOL_DEFINITIONS.get(name)
    if not defn:
        return {
            "success": False,
            "error": f"Tool '{name}' not found",
            "message": f"Tool '{name}' is not registered.",
        }

    fn = defn.executor
    is_midmarket_tool = "midmarket" in defn.tags
    observation = nullcontext()
    if is_midmarket_tool:
        from apps.artagent.usecases.midmarket_credit_cards.backend.observability import (
            observe_operation,
        )

        observation = observe_operation(
            "tool",
            attributes={
                "tool.name": name,
                "orchestration.mode": context.orchestration_mode if context else "unknown",
                "correlation.id": context.correlation_id if context else "unavailable",
                "session.id": context.session_id if context else "unavailable",
            },
        )
    try:
        with observation as operation:
            positional, keyword = _prepare_args(fn, arguments, context)
            if inspect.iscoroutinefunction(fn):
                result = await fn(*positional, **keyword)
            else:
                result = await asyncio.to_thread(fn, *positional, **keyword)

            normalized = result if isinstance(result, dict) else {"success": True, "result": result}
            if is_midmarket_tool:
                code = str(normalized.get("code", "tool_completed"))
                if normalized.get("success") is False:
                    operation.fail(code=code)
                else:
                    operation.set_result(code=code, result_count=1)
            return normalized

    except Exception as exc:
        if getattr(exc, "propagate_from_tool_registry", False):
            raise
        if is_midmarket_tool:
            logger.error("Commercial-card tool execution failed", extra={"tool_name": name})
            return {
                "success": False,
                "error": "internal_error",
                "message": "Tool execution could not be completed.",
            }
        logger.exception("Tool '%s' execution failed", name)
        return {
            "success": False,
            "error": str(exc),
            "message": f"Tool execution failed: {exc}",
        }


# ═══════════════════════════════════════════════════════════════════════════════
# INITIALIZATION
# ═══════════════════════════════════════════════════════════════════════════════


def initialize_tools() -> int:
    """
    Load and register all tools.

    Robust loading: if individual tool modules fail to import, they are logged
    as warnings but do not prevent other tools from loading.

    Returns the number of tools registered.
    """
    global _INITIALIZED

    if _INITIALIZED:
        logger.debug("Tools already initialized, skipping")
        return len(_TOOL_DEFINITIONS)

    # Import tool modules - this triggers their registration
    # Each module registers its tools at import time via register_tool()
    # Wrapped in try-except to prevent single tool failures from breaking all tools

    tool_modules = [
        (
            "auth",
            lambda: __import__("apps.artagent.backend.registries.toolstore.auth", fromlist=[""]),
        ),
        (
            "call_transfer",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.call_transfer", fromlist=[""]
            ),
        ),
        (
            "compliance",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.compliance", fromlist=[""]
            ),
        ),
        (
            "customer_intelligence",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.customer_intelligence", fromlist=[""]
            ),
        ),
        # decline_codes.py removed - tools now discovered dynamically via MCP client (/tools/list)
        (
            "escalation",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.escalation", fromlist=[""]
            ),
        ),
        (
            "fraud",
            lambda: __import__("apps.artagent.backend.registries.toolstore.fraud", fromlist=[""]),
        ),
        (
            "handoffs",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.handoffs", fromlist=[""]
            ),
        ),
        (
            "knowledge_base",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.knowledge_base", fromlist=[""]
            ),
        ),
        (
            "personalized_greeting",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.personalized_greeting", fromlist=[""]
            ),
        ),
        (
            "rag_retrieval",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.rag_retrieval", fromlist=[""]
            ),
        ),
        (
            "transfer_agency",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.transfer_agency", fromlist=[""]
            ),
        ),
        (
            "voicemail",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.voicemail", fromlist=[""]
            ),
        ),
        # ("document_intelligence", lambda: __import__("apps.artagent.backend.registries.toolstore.document_intelligence", fromlist=[""])),
        # Banking tools
        (
            "banking.banking",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.banking.banking", fromlist=[""]
            ),
        ),
        (
            "banking.investments",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.banking.investments", fromlist=[""]
            ),
        ),
        # Insurance tools
        (
            "insurance.fnol",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.insurance.fnol", fromlist=[""]
            ),
        ),
        (
            "insurance.policy",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.insurance.policy", fromlist=[""]
            ),
        ),
        (
            "insurance.subro",
            lambda: __import__(
                "apps.artagent.backend.registries.toolstore.insurance.subro", fromlist=[""]
            ),
        ),
    ]

    failed_modules = []
    for module_name, import_func in tool_modules:
        try:
            import_func()
            logger.debug(f"✓ Loaded tool module: {module_name}")
        except Exception as e:
            failed_modules.append(module_name)
            logger.warning(
                f"Failed to load tool module '{module_name}': {type(e).__name__}: {e}",
                exc_info=False,  # Set to True for full stack trace in debug mode
            )

    from apps.artagent.backend.registries.usecase_index import get_use_case_registrations

    for registration in get_use_case_registrations():
        declared_names = set(registration.tool_names)
        module_names = set(registration.tool_modules)
        foreign_duplicates = sorted(
            name
            for name in declared_names & set(_TOOL_DEFINITIONS)
            if _TOOL_DEFINITIONS[name].executor.__module__ not in module_names
        )
        if foreign_duplicates:
            raise ValueError(
                f"Use case {registration.name!r} declares duplicate tools: "
                f"{foreign_duplicates}"
            )
        imported_modules = []
        for module_name in registration.tool_modules:
            imported_modules.append(importlib.import_module(module_name))
        missing = sorted(declared_names - set(_TOOL_DEFINITIONS))
        if missing:
            for module in imported_modules:
                importlib.reload(module)
            missing = sorted(declared_names - set(_TOOL_DEFINITIONS))
        if missing:
            raise ValueError(
                f"Use case {registration.name!r} did not register declared tools: {missing}"
            )

    _INITIALIZED = True

    if failed_modules:
        logger.warning(
            f"Tool registry initialized with {len(_TOOL_DEFINITIONS)} tools. "
            f"Failed to load {len(failed_modules)} modules: {', '.join(failed_modules)}"
        )
    else:
        logger.debug(f"Tool registry initialized successfully with {len(_TOOL_DEFINITIONS)} tools")

    return len(_TOOL_DEFINITIONS)


def reset_registry() -> None:
    """Reset the registry (for testing)."""
    global _INITIALIZED
    _TOOL_DEFINITIONS.clear()
    _INITIALIZED = False


__all__ = [
    "register_tool",
    "get_tool_schema",
    "get_tool_executor",
    "get_tool_definition",
    "is_handoff_tool",
    "list_tools",
    "get_tools_for_agent",
    "execute_tool",
    "initialize_tools",
    "reset_registry",
    "ToolDefinition",
    "ToolExecutionContext",
    "ToolExecutor",
    "ToolSource",
    # MCP-specific exports
    "register_mcp_tool",
    "unregister_mcp_tools",
    "list_mcp_tools",
    "get_tool_source",
    "is_mcp_tool",
]
