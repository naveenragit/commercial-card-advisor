"""Ordered canonical AG-UI adapters over the retained projection store."""

from __future__ import annotations

from typing import Any

from .projection import ProjectionEventType, RedisProjectionStore, RetainedProjectionEvent
from .session_security import SessionBinding


class ProjectionPublisher:
    """Project domain-neutral voice boundaries without owning model or tool execution."""

    def __init__(
        self,
        store: RedisProjectionStore,
        binding: SessionBinding,
        *,
        agent_instance_id: str,
    ) -> None:
        self._store = store
        self._binding = binding
        self._agent_instance_id = agent_instance_id

    async def text_message(
        self,
        *,
        message_id: str,
        role: str,
        content: str,
        turn_id: str | None = None,
    ) -> tuple[RetainedProjectionEvent, ...]:
        return (
            await self._append(
                ProjectionEventType.TEXT_MESSAGE_START,
                {"messageId": message_id, "role": role},
                turn_id=turn_id,
            ),
            await self._append(
                ProjectionEventType.TEXT_MESSAGE_CONTENT,
                {"messageId": message_id, "delta": content},
                turn_id=turn_id,
            ),
            await self._append(
                ProjectionEventType.TEXT_MESSAGE_END,
                {"messageId": message_id},
                turn_id=turn_id,
            ),
        )

    async def tool_call_start(
        self,
        *,
        tool_call_id: str,
        tool_name: str,
        parent_message_id: str | None = None,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        payload = {"toolCallId": tool_call_id, "toolCallName": tool_name}
        if parent_message_id is not None:
            payload["parentMessageId"] = parent_message_id
        return await self._append(ProjectionEventType.TOOL_CALL_START, payload, turn_id=turn_id)

    async def tool_call_args(
        self,
        *,
        tool_call_id: str,
        delta: str,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        return await self._append(
            ProjectionEventType.TOOL_CALL_ARGS,
            {"toolCallId": tool_call_id, "delta": delta},
            turn_id=turn_id,
        )

    async def tool_call_end(
        self,
        *,
        tool_call_id: str,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        return await self._append(
            ProjectionEventType.TOOL_CALL_END,
            {"toolCallId": tool_call_id},
            turn_id=turn_id,
        )

    async def tool_call_result(
        self,
        *,
        message_id: str,
        tool_call_id: str,
        content: str,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        return await self._append(
            ProjectionEventType.TOOL_CALL_RESULT,
            {
                "messageId": message_id,
                "toolCallId": tool_call_id,
                "content": content,
                "role": "tool",
            },
            turn_id=turn_id,
        )

    async def state_delta(
        self,
        delta: list[dict[str, Any]],
        *,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        return await self._append(
            ProjectionEventType.STATE_DELTA,
            {"delta": delta},
            turn_id=turn_id,
        )

    async def custom(
        self,
        name: str,
        value: dict[str, Any],
        *,
        turn_id: str | None = None,
    ) -> RetainedProjectionEvent:
        return await self._append(
            ProjectionEventType.CUSTOM,
            {"name": name, "value": value},
            turn_id=turn_id,
        )

    async def handoff(
        self,
        *,
        previous_agent: str,
        active_agent: str,
        turn_id: str | None = None,
    ) -> tuple[RetainedProjectionEvent, RetainedProjectionEvent]:
        custom_event = await self.custom(
            "agent_handoff",
            {
                "version": 1,
                "previousAgent": previous_agent,
                "activeAgent": active_agent,
            },
            turn_id=turn_id,
        )
        state_event = await self.state_delta(
            [{"op": "replace", "path": "/activeAgent", "value": active_agent}],
            turn_id=turn_id,
        )
        return custom_event, state_event

    async def _append(
        self,
        event_type: ProjectionEventType,
        payload: dict[str, Any],
        *,
        turn_id: str | None,
    ) -> RetainedProjectionEvent:
        return await self._store.append(
            self._binding,
            agent_instance_id=self._agent_instance_id,
            event_type=event_type,
            payload=payload,
            turn_id=turn_id,
        )


__all__ = ["ProjectionPublisher"]