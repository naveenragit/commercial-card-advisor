"""Retained projection lifecycle for one managed Python voice connection."""

from __future__ import annotations

import uuid

from .projection import ProjectionEventType, RedisProjectionStore
from .session_security import SessionBinding


async def start_voice_projection(
    store: RedisProjectionStore,
    binding: SessionBinding,
) -> str:
    """Mint a fresh agent instance and persist its single start event."""
    agent_instance_id = str(uuid.uuid4())
    await store.append(
        binding,
        agent_instance_id=agent_instance_id,
        event_type=ProjectionEventType.RUN_STARTED,
        payload={
            "threadId": binding.session_id,
            "runId": agent_instance_id,
            "orchestrationMode": binding.orchestration_mode,
        },
    )
    return agent_instance_id


async def finish_voice_projection(
    store: RedisProjectionStore,
    binding: SessionBinding,
    *,
    agent_instance_id: str,
    error_code: str | None = None,
) -> None:
    """Persist the one terminal event for a managed voice connection."""
    event_type = (
        ProjectionEventType.RUN_ERROR
        if error_code is not None
        else ProjectionEventType.RUN_FINISHED
    )
    payload = (
        {"message": "Voice session ended unexpectedly", "code": error_code}
        if error_code is not None
        else {}
    )
    await store.append(
        binding,
        agent_instance_id=agent_instance_id,
        event_type=event_type,
        payload=payload,
    )