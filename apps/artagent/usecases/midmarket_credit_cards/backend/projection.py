"""Retained, owner-bound UI projection events backed by Redis Streams."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Protocol

from .projection_metrics import ProjectionMetrics, get_projection_metrics
from .session_security import SessionBinding


class ProjectionCursorError(Exception):
    """Raised when a projection cursor is invalid for a retained stream."""


# The browser projection contract validates identifier fields (including turnId)
# against ^[a-z0-9][a-z0-9_-]{2,127}$. A single event whose turnId fails that
# check makes the frontend SSE reader throw and permanently drop the stream, so
# we normalize any provider-supplied turn identifier (e.g. a mixed-case VoiceLive
# call id) to a compliant value here — the single choke point every event passes
# through — or drop it to null when it cannot be made compliant.
_TURN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{2,127}$")


def _normalize_turn_id(turn_id: str | None) -> str | None:
    """Coerce a turn identifier into the browser-safe identifier grammar."""
    if not turn_id:
        return None
    candidate = re.sub(r"[^a-z0-9_-]", "-", turn_id.lower()).lstrip("-_")[:128]
    return candidate if _TURN_ID_PATTERN.fullmatch(candidate) else None


class ProjectionEventType(StrEnum):
    """AG-UI event vocabulary retained by the attach-only projection."""

    RUN_STARTED = "RUN_STARTED"
    TEXT_MESSAGE_START = "TEXT_MESSAGE_START"
    TEXT_MESSAGE_CONTENT = "TEXT_MESSAGE_CONTENT"
    TEXT_MESSAGE_END = "TEXT_MESSAGE_END"
    TOOL_CALL_START = "TOOL_CALL_START"
    TOOL_CALL_ARGS = "TOOL_CALL_ARGS"
    TOOL_CALL_END = "TOOL_CALL_END"
    TOOL_CALL_RESULT = "TOOL_CALL_RESULT"
    STATE_DELTA = "STATE_DELTA"
    CUSTOM = "CUSTOM"
    RUN_FINISHED = "RUN_FINISHED"
    RUN_ERROR = "RUN_ERROR"


def validate_projection_payload(
    event_type: ProjectionEventType,
    payload: dict[str, Any],
) -> None:
    """Reject malformed AG-UI event bodies before lifecycle or sequence mutation."""
    required_fields: dict[ProjectionEventType, frozenset[str]] = {
        ProjectionEventType.RUN_STARTED: frozenset({"threadId", "runId"}),
        ProjectionEventType.TEXT_MESSAGE_START: frozenset({"messageId", "role"}),
        ProjectionEventType.TEXT_MESSAGE_CONTENT: frozenset({"messageId", "delta"}),
        ProjectionEventType.TEXT_MESSAGE_END: frozenset({"messageId"}),
        ProjectionEventType.TOOL_CALL_START: frozenset({"toolCallId", "toolCallName"}),
        ProjectionEventType.TOOL_CALL_ARGS: frozenset({"toolCallId", "delta"}),
        ProjectionEventType.TOOL_CALL_END: frozenset({"toolCallId"}),
        ProjectionEventType.TOOL_CALL_RESULT: frozenset({"messageId", "toolCallId", "content"}),
        ProjectionEventType.STATE_DELTA: frozenset({"delta"}),
        ProjectionEventType.CUSTOM: frozenset({"name", "value"}),
        ProjectionEventType.RUN_FINISHED: frozenset(),
        ProjectionEventType.RUN_ERROR: frozenset({"message", "code"}),
    }
    if not required_fields[event_type].issubset(payload):
        raise ValueError(f"{event_type.value} projection payload is invalid")

    identifier_fields = {
        "threadId",
        "runId",
        "messageId",
        "toolCallId",
        "toolCallName",
        "name",
        "code",
    }
    if any(
        field in payload and (not isinstance(payload[field], str) or not payload[field])
        for field in identifier_fields
    ):
        raise ValueError(f"{event_type.value} projection payload is invalid")
    if event_type is ProjectionEventType.TEXT_MESSAGE_START and payload["role"] not in {
        "developer",
        "system",
        "assistant",
        "user",
        "tool",
    }:
        raise ValueError("TEXT_MESSAGE_START projection payload is invalid")
    if event_type in {
        ProjectionEventType.TEXT_MESSAGE_CONTENT,
        ProjectionEventType.TOOL_CALL_ARGS,
    } and (not isinstance(payload["delta"], str) or not payload["delta"]):
        raise ValueError(f"{event_type.value} projection payload is invalid")
    if event_type is ProjectionEventType.TOOL_CALL_RESULT and (
        not isinstance(payload["content"], str) or not payload["content"]
    ):
        raise ValueError("TOOL_CALL_RESULT projection payload is invalid")
    if event_type is ProjectionEventType.STATE_DELTA:
        _validate_json_patch(payload["delta"])
    if event_type is ProjectionEventType.CUSTOM:
        value = payload["value"]
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("version"), int)
            or isinstance(value.get("version"), bool)
            or value["version"] < 1
        ):
            raise ValueError("CUSTOM projection payload is invalid")


def _validate_json_patch(delta: object) -> None:
    if not isinstance(delta, list) or not delta:
        raise ValueError("STATE_DELTA projection payload is invalid")
    for operation in delta:
        if not isinstance(operation, dict):
            raise ValueError("STATE_DELTA projection payload is invalid")
        op = operation.get("op")
        path = operation.get("path")
        if op not in {"add", "remove", "replace", "move", "copy", "test"} or not isinstance(
            path, str
        ):
            raise ValueError("STATE_DELTA projection payload is invalid")
        required = {"op", "path"}
        if op in {"add", "replace", "test"}:
            required.add("value")
        if op in {"move", "copy"}:
            required.add("from")
            if not isinstance(operation.get("from"), str):
                raise ValueError("STATE_DELTA projection payload is invalid")
        if set(operation) != required:
            raise ValueError("STATE_DELTA projection payload is invalid")


@dataclass(frozen=True, slots=True)
class ProjectionEvent:
    """One retained projection event with server-side ownership metadata."""

    event_id: str
    tenant_id: str
    subject: str
    session_id: str
    agent_instance_id: str
    turn_id: str | None
    sequence: int
    timestamp: int
    type: str
    payload: dict[str, Any]

    def client_value(self) -> dict[str, Any]:
        """Return the display-safe event without server-side owner fields."""
        return {
            "eventId": self.event_id,
            "sessionId": self.session_id,
            "agentInstanceId": self.agent_instance_id,
            "turnId": self.turn_id,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "type": self.type,
            "payload": self.payload,
        }


@dataclass(frozen=True, slots=True)
class RetainedProjectionEvent:
    """Projection event paired with its resumable Redis cursor."""

    cursor: str
    event: ProjectionEvent


@dataclass(frozen=True, slots=True)
class ProjectionReplay:
    """Bounded replay result with explicit trim-gap signaling."""

    events: tuple[RetainedProjectionEvent, ...]
    cursor: str | None
    gap: bool


class ProjectionRedis(Protocol):
    """Shared Redis operations required by the retained projection."""

    async def increment_value_async(
        self,
        key: str,
        *,
        ttl_seconds: int | None = None,
    ) -> int: ...

    async def publish_event_async(
        self,
        stream_key: str,
        event_data: dict[str, Any],
        *,
        max_length: int | None = None,
        ttl_seconds: int | None = None,
    ) -> str: ...

    async def read_stream_bounds_async(self, stream_key: str) -> tuple[str, str] | None: ...

    async def read_events_blocking_async(
        self,
        stream_key: str,
        last_id: str = "$",
        block_ms: int = 30000,
        count: int = 1,
    ) -> list[object] | None: ...

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool: ...

    async def get_value_async(self, key: str) -> str | None: ...

    async def delete_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
    ) -> bool: ...

    async def delete_session_async(self, session_id: str) -> int: ...


class RedisProjectionStore:
    """Persist and replay bounded commercial-card projection events."""

    def __init__(
        self,
        redis_manager: ProjectionRedis,
        *,
        max_events: int = 500,
        max_event_bytes: int = 65536,
        ttl_seconds: int = 3600,
        metrics: ProjectionMetrics | None = None,
    ) -> None:
        if max_events <= 0 or max_event_bytes <= 0 or ttl_seconds <= 0:
            raise ValueError("Projection retention limits must be positive")
        self._redis = redis_manager
        self._max_events = max_events
        self._max_event_bytes = max_event_bytes
        self._ttl_seconds = ttl_seconds
        self._metrics = metrics or get_projection_metrics()

    async def append(
        self,
        binding: SessionBinding,
        *,
        agent_instance_id: str,
        event_type: ProjectionEventType,
        payload: dict[str, Any],
        turn_id: str | None = None,
        now: int | None = None,
    ) -> RetainedProjectionEvent:
        """Persist one event before making it available to any consumer."""
        validate_projection_payload(event_type, payload)
        turn_id = _normalize_turn_id(turn_id)
        event_id = str(uuid.uuid4())
        timestamp = int(time.time()) if now is None else now
        preflight_event = ProjectionEvent(
            event_id=event_id,
            tenant_id=binding.tenant_id,
            subject=binding.subject,
            session_id=binding.session_id,
            agent_instance_id=agent_instance_id,
            turn_id=turn_id,
            sequence=2**63 - 1,
            timestamp=timestamp,
            type=event_type.value,
            payload=payload,
        )
        if len(self._serialize(preflight_event).encode("utf-8")) > self._max_event_bytes:
            raise ValueError("Projection event exceeds the retained byte limit")

        lifecycle_claim = await self._validate_lifecycle(
            binding.session_id,
            agent_instance_id=agent_instance_id,
            event_type=event_type,
        )
        sequence = await self._redis.increment_value_async(
            self._sequence_key(binding.session_id),
            ttl_seconds=self._ttl_seconds,
        )
        event = ProjectionEvent(
            event_id=event_id,
            tenant_id=binding.tenant_id,
            subject=binding.subject,
            session_id=binding.session_id,
            agent_instance_id=agent_instance_id,
            turn_id=turn_id,
            sequence=sequence,
            timestamp=timestamp,
            type=event_type.value,
            payload=payload,
        )
        serialized_event = self._serialize(event)
        try:
            cursor = await self._redis.publish_event_async(
                self._stream_key(binding.session_id),
                {"event": serialized_event},
                max_length=self._max_events,
                ttl_seconds=self._ttl_seconds,
            )
        except Exception:
            if lifecycle_claim is not None:
                try:
                    await self._redis.delete_value_if_equals_async(*lifecycle_claim)
                except Exception:
                    pass
            raise
        try:
            self._metrics.record_append(event_type.value)
        except Exception:
            pass
        return RetainedProjectionEvent(cursor=cursor, event=event)

    @staticmethod
    def _serialize(event: ProjectionEvent) -> str:
        return json.dumps(asdict(event), separators=(",", ":"), sort_keys=True)

    async def _validate_lifecycle(
        self,
        session_id: str,
        *,
        agent_instance_id: str,
        event_type: ProjectionEventType,
    ) -> tuple[str, str] | None:
        lifecycle_key = self._lifecycle_key(session_id, agent_instance_id)
        terminal_key = self._terminal_key(session_id, agent_instance_id)
        current = await self._redis.get_value_async(lifecycle_key)
        terminal = await self._redis.get_value_async(terminal_key)
        if event_type is ProjectionEventType.RUN_STARTED:
            if terminal is not None:
                raise ProjectionCursorError("Projection lifecycle already ended")
            created = await self._redis.set_value_if_absent_async(
                lifecycle_key,
                "active",
                ttl_seconds=self._ttl_seconds,
            )
            if not created:
                raise ProjectionCursorError("Projection lifecycle already exists")
            return lifecycle_key, "active"
        if current != "active":
            raise ProjectionCursorError("Projection lifecycle is not active")
        if terminal is not None:
            raise ProjectionCursorError("Projection lifecycle already ended")
        if event_type in {ProjectionEventType.RUN_FINISHED, ProjectionEventType.RUN_ERROR}:
            terminal_created = await self._redis.set_value_if_absent_async(
                terminal_key,
                event_type.value,
                ttl_seconds=self._ttl_seconds,
            )
            if not terminal_created:
                raise ProjectionCursorError("Projection lifecycle already ended")
            return terminal_key, event_type.value
        return None

    async def replay(
        self,
        binding: SessionBinding,
        *,
        cursor: str | None,
        limit: int = 100,
        block_ms: int = 1,
    ) -> ProjectionReplay:
        """Replay retained events after a cursor without executing model or tool work."""
        if limit <= 0 or limit > self._max_events:
            raise ValueError("Replay limit is invalid")
        if block_ms < 0:
            raise ValueError("Replay block interval is invalid")
        effective_block_ms = max(1, block_ms)

        stream_key = self._stream_key(binding.session_id)
        requested_cursor = cursor or "0-0"
        self._compare_cursor(requested_cursor, requested_cursor)
        bounds = await self._redis.read_stream_bounds_async(stream_key)
        if bounds is None:
            if requested_cursor != "0-0":
                self._record_gap()
                return ProjectionReplay(events=(), cursor=None, gap=True)
            raw = await self._redis.read_events_blocking_async(
                stream_key,
                last_id=requested_cursor,
                block_ms=effective_block_ms,
                count=limit,
            )
            events = self._decode(raw, binding)
            self._record_replay(events)
            next_cursor = events[-1].cursor if events else requested_cursor
            return ProjectionReplay(events=events, cursor=next_cursor, gap=False)

        first_cursor, last_cursor = bounds
        if self._compare_cursor(requested_cursor, last_cursor) > 0:
            raise ProjectionCursorError("Projection cursor is invalid")
        if requested_cursor != "0-0" and self._compare_cursor(requested_cursor, first_cursor) < 0:
            self._record_gap()
            return ProjectionReplay(events=(), cursor=last_cursor, gap=True)

        raw = await self._redis.read_events_blocking_async(
            stream_key,
            last_id=requested_cursor,
            block_ms=effective_block_ms,
            count=limit,
        )
        events = self._decode(raw, binding)
        self._record_replay(events)
        next_cursor = events[-1].cursor if events else requested_cursor
        return ProjectionReplay(events=events, cursor=next_cursor, gap=False)

    async def clear(self, binding: SessionBinding) -> None:
        """Delete retained display events and sequence state for one session."""
        await self._redis.delete_session_async(self._stream_key(binding.session_id))
        await self._redis.delete_session_async(self._sequence_key(binding.session_id))

    def _record_replay(self, events: tuple[RetainedProjectionEvent, ...]) -> None:
        if not events:
            return
        try:
            self._metrics.record_replay(len(events))
            now = int(time.time())
            for retained in events:
                self._metrics.record_lag(max(0, now - retained.event.timestamp))
        except Exception:
            pass

    def _record_gap(self) -> None:
        try:
            self._metrics.record_gap()
        except Exception:
            pass

    @staticmethod
    def _decode(
        raw: list[object] | None,
        binding: SessionBinding,
    ) -> tuple[RetainedProjectionEvent, ...]:
        if not raw:
            return ()

        decoded: list[RetainedProjectionEvent] = []
        try:
            for _, entries in raw:
                for cursor, fields in entries:
                    event = ProjectionEvent(**json.loads(fields["event"]))
                    if (
                        event.tenant_id != binding.tenant_id
                        or event.subject != binding.subject
                        or event.session_id != binding.session_id
                    ):
                        raise ProjectionCursorError("Projection stream is unavailable")
                    decoded.append(RetainedProjectionEvent(cursor=str(cursor), event=event))
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise ProjectionCursorError("Projection stream is unavailable") from exc
        return tuple(decoded)

    @staticmethod
    def _compare_cursor(left: str, right: str) -> int:
        try:
            left_parts = tuple(int(value) for value in left.split("-", maxsplit=1))
            right_parts = tuple(int(value) for value in right.split("-", maxsplit=1))
        except ValueError as exc:
            raise ProjectionCursorError("Projection cursor is invalid") from exc
        return (left_parts > right_parts) - (left_parts < right_parts)

    @staticmethod
    def _stream_key(session_id: str) -> str:
        return f"midmarket-cards:projection:{{{session_id}}}:events"

    @staticmethod
    def _sequence_key(session_id: str) -> str:
        return f"midmarket-cards:projection:{{{session_id}}}:sequence"

    @staticmethod
    def _lifecycle_key(session_id: str, agent_instance_id: str) -> str:
        return f"midmarket-cards:projection:{{{session_id}}}:lifecycle:{agent_instance_id}"

    @staticmethod
    def _terminal_key(session_id: str, agent_instance_id: str) -> str:
        return f"midmarket-cards:projection:{{{session_id}}}:terminal:{agent_instance_id}"
