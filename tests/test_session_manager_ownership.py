from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.pools.session_manager import ThreadSafeSessionManager


@pytest.mark.asyncio
async def test_stale_websocket_cannot_remove_replacement_session() -> None:
    manager = ThreadSafeSessionManager()
    first = SimpleNamespace(state=SimpleNamespace())
    replacement = SimpleNamespace(state=SimpleNamespace())

    await manager.add_session("session-a", object(), first)
    await manager.add_session("session-a", object(), replacement)

    assert await manager.remove_session("session-a", websocket=first) is False
    assert await manager.get_session_context("session-a") is replacement.state.session_context
    assert await manager.remove_session("session-a", websocket=replacement) is True