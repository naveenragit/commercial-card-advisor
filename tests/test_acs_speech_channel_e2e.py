from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.websockets import WebSocketState

from apps.artagent.backend.api.v1.endpoints import media
from apps.artagent.backend.voice import TransportType
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    SessionAuthority,
    SessionBinding,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.voice_lease import (
    RedisVoiceSessionLease,
)
from src.enums.stream_modes import StreamMode


class FakeRedis:
    def __init__(self, values: dict[str, str | bytes] | None = None) -> None:
        self.values = values or {}
        self.requests: list[str] = []

    async def get_value_async(self, key: str):
        self.requests.append(key)
        return self.values.get(key)

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        del ttl_seconds
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
    ) -> bool:
        if self.values.get(key) != expected_value:
            return False
        del self.values[key]
        return True

    async def expire_value_if_equals_async(
        self,
        key: str,
        expected_value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        del ttl_seconds
        return self.values.get(key) == expected_value


class FakeBindingStore:
    def __init__(self, binding: SessionBinding | None = None) -> None:
        self.binding = binding

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        del ttl_seconds
        self.binding = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        if self.binding is not None and self.binding.session_id == session_id:
            return self.binding
        return None


class FakeConnectionManager:
    def __init__(self) -> None:
        self.meta = SimpleNamespace(handler=None)
        self.register = AsyncMock(return_value="conn-1")
        self.unregister = AsyncMock()
        self.get_connection_meta = AsyncMock(return_value=self.meta)
        self.get_call_context = AsyncMock(return_value=None)


class FakeSessionMetrics:
    def __init__(self) -> None:
        self.increment_connected = AsyncMock()
        self.increment_disconnected = AsyncMock()


class FakeWebSocket:
    def __init__(
        self,
        *,
        messages: list[dict] | None = None,
        call_connection_id: str = "call-123",
        redis_values: dict[str, str | bytes] | None = None,
        query_session_id: str | None = None,
        managed_binding: SessionBinding | None = None,
    ) -> None:
        self.query_params = {"call_connection_id": call_connection_id}
        if query_session_id is not None:
            self.query_params["session_id"] = query_session_id
        self.headers = {}
        self.state = SimpleNamespace()
        self.client_state = WebSocketState.CONNECTED
        self.application_state = WebSocketState.CONNECTED
        self.closed = False
        self.close_code: int | None = None
        self.messages = list(messages or [])
        app_state = SimpleNamespace(
            redis=FakeRedis(redis_values),
            conn_manager=FakeConnectionManager(),
            session_metrics=FakeSessionMetrics(),
        )
        if managed_binding is not None:
            app_state.midmarket_cards_session_authority = SessionAuthority(
                FakeBindingStore(managed_binding),
                signing_key="s" * 32,
                allowed_origins={"https://cards.example.test"},
            )
            app_state.midmarket_cards_voice_lease = RedisVoiceSessionLease(
                app_state.redis,
                ttl_seconds=30,
            )
            app_state.midmarket_cards_projection_store = RedisProjectionStore.__new__(
                RedisProjectionStore
            )
            app_state.midmarket_cards_data_resources = object()
        self.app = SimpleNamespace(state=app_state)

    async def receive(self):
        if self.messages:
            return self.messages.pop(0)
        return {"type": "websocket.close", "code": 1000}

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed = True
        self.close_code = code
        self.client_state = WebSocketState.DISCONNECTED
        self.application_state = WebSocketState.DISCONNECTED


class FakeSpeechHandler:
    def __init__(self) -> None:
        self.start = AsyncMock()
        self.stop = AsyncMock()
        self.handle_media_message = AsyncMock()
        self.handle_audio_data = AsyncMock()
        self.handle_transcription_message = AsyncMock()


@pytest.mark.asyncio
async def test_create_media_handler_uses_speech_channel_for_acs_media(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ACS MEDIA mode must create VoiceHandler, not a VoiceLive warm connection."""
    websocket = FakeWebSocket()
    fake_handler = FakeSpeechHandler()
    captured = {}

    async def fake_create(config, app_state):
        captured["config"] = config
        captured["app_state"] = app_state
        return fake_handler

    async def fail_if_voicelive_warmup_is_used(*args, **kwargs):
        raise AssertionError("ACS speech channel should not consume VoiceLive warmup")

    monkeypatch.setattr(media.VoiceHandler, "create", fake_create)
    monkeypatch.setattr(
        media,
        "consume_voicelive_call_warmup",
        fail_if_voicelive_warmup_is_used,
    )

    handler = await media._create_media_handler(
        websocket=websocket,
        call_connection_id="call-123",
        session_id="session-123",
        stream_mode=StreamMode.MEDIA,
    )

    assert handler is fake_handler
    assert captured["app_state"] is websocket.app.state
    assert captured["config"].transport == TransportType.ACS
    assert captured["config"].stream_mode == StreamMode.MEDIA
    assert captured["config"].call_connection_id == "call-123"
    assert captured["config"].session_id == "session-123"


@pytest.mark.asyncio
async def test_process_media_stream_dispatches_acs_json_to_speech_handler() -> None:
    payload = {
        "kind": "AudioData",
        "audioData": {"data": "AAAA", "timestamp": "2026-06-25T00:00:00Z"},
    }
    websocket = FakeWebSocket(
        messages=[
            {"type": "websocket.receive", "text": json.dumps(payload)},
            {"type": "websocket.close", "code": 1000},
        ]
    )
    handler = FakeSpeechHandler()

    await media._process_media_stream(
        websocket,
        handler,
        call_connection_id="call-123",
        stream_mode=StreamMode.MEDIA,
    )

    handler.handle_media_message.assert_awaited_once_with(payload)
    handler.handle_audio_data.assert_not_called()
    handler.handle_transcription_message.assert_not_called()


@pytest.mark.asyncio
async def test_acs_media_stream_speech_channel_end_to_end(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise ACS media websocket flow through speech-channel handler lifecycle."""
    payload = {"kind": "AudioData", "audioData": {"data": "AAAA"}}
    websocket = FakeWebSocket(
        messages=[
            {"type": "websocket.receive", "text": json.dumps(payload)},
            {"type": "websocket.close", "code": 1000},
        ],
        call_connection_id="call-acs-speech",
        redis_values={
            "call_stream_mode:call-acs-speech": b"media",
            "call_session_map:call-acs-speech": b"browser-session-1",
        },
    )
    handler = FakeSpeechHandler()
    captured = {}

    async def fake_send_agent_inventory(*args, **kwargs):
        return None

    async def fake_create(config, app_state):
        captured["config"] = config
        captured["app_state"] = app_state
        return handler

    async def fail_if_voicelive_warmup_is_used(*args, **kwargs):
        raise AssertionError("ACS speech channel should not consume VoiceLive warmup")

    monkeypatch.setattr(media, "send_agent_inventory", fake_send_agent_inventory)
    monkeypatch.setattr(media.VoiceHandler, "create", fake_create)
    monkeypatch.setattr(
        media,
        "consume_voicelive_call_warmup",
        fail_if_voicelive_warmup_is_used,
    )

    await media.acs_media_stream(websocket)

    websocket.app.state.conn_manager.register.assert_awaited_once()
    websocket.app.state.conn_manager.get_connection_meta.assert_awaited_once_with("conn-1")
    websocket.app.state.conn_manager.unregister.assert_awaited_once_with("conn-1")
    websocket.app.state.session_metrics.increment_connected.assert_awaited_once()
    websocket.app.state.session_metrics.increment_disconnected.assert_awaited_once()

    assert websocket.state.stream_mode == StreamMode.MEDIA
    assert websocket.state.session_id == "browser-session-1"
    assert websocket.state.call_connection_id == "call-acs-speech"
    assert websocket.app.state.conn_manager.meta.handler["media_handler"] is handler

    assert captured["app_state"] is websocket.app.state
    assert captured["config"].transport == TransportType.ACS
    assert captured["config"].stream_mode == StreamMode.MEDIA
    assert captured["config"].session_id == "browser-session-1"
    assert captured["config"].call_connection_id == "call-acs-speech"

    handler.start.assert_awaited_once()
    handler.handle_media_message.assert_awaited_once_with(payload)
    handler.handle_audio_data.assert_not_called()
    handler.stop.assert_awaited_once()
    assert websocket.closed is True


@pytest.mark.asyncio
async def test_mapped_acs_call_owns_and_finishes_retained_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = int(time.time())
    binding = SessionBinding(
        session_id="managed-session-1",
        tenant_id="tenant-1",
        subject="operator-1",
        account_id="account-1",
        scenario=SessionAuthority.SCENARIO,
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE.value,
        created_at=now,
        expires_at=now + 600,
    )
    websocket = FakeWebSocket(
        call_connection_id="call-managed",
        redis_values={
            "call_stream_mode:call-managed": b"media",
            "call_session_map:call-managed": binding.session_id.encode(),
        },
        managed_binding=binding,
    )
    handler = FakeSpeechHandler()
    start_projection = AsyncMock(return_value="agent-instance-1")
    finish_projection = AsyncMock()

    monkeypatch.setattr(media, "send_agent_inventory", AsyncMock())
    monkeypatch.setattr(media.VoiceHandler, "create", AsyncMock(return_value=handler))
    monkeypatch.setattr(media, "start_voice_projection", start_projection)
    monkeypatch.setattr(media, "finish_voice_projection", finish_projection)

    await media.acs_media_stream(websocket)

    start_projection.assert_awaited_once_with(
        websocket.app.state.midmarket_cards_projection_store,
        binding,
    )
    finish_projection.assert_awaited_once_with(
        websocket.app.state.midmarket_cards_projection_store,
        binding,
        agent_instance_id="agent-instance-1",
        error_code=None,
    )
    context = websocket.state.tool_execution_context
    assert context.session_id == binding.session_id
    assert context.account_id == binding.account_id
    assert context.tenant_id == binding.tenant_id
    assert context.subject == binding.subject
    assert context.repositories is websocket.app.state.midmarket_cards_data_resources
    lease_key = f"midmarket-cards:voice-owner:{{{binding.session_id}}}"
    assert lease_key not in websocket.app.state.redis.values


@pytest.mark.asyncio
async def test_query_session_id_cannot_activate_managed_acs_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = int(time.time())
    binding = SessionBinding(
        session_id="managed-session-1",
        tenant_id="tenant-1",
        subject="operator-1",
        account_id="account-1",
        scenario=SessionAuthority.SCENARIO,
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE.value,
        created_at=now,
        expires_at=now + 600,
    )
    websocket = FakeWebSocket(
        call_connection_id="call-unmapped",
        query_session_id=binding.session_id,
        managed_binding=binding,
    )
    handler = FakeSpeechHandler()
    start_projection = AsyncMock(return_value="agent-instance-1")

    monkeypatch.setattr(media, "send_agent_inventory", AsyncMock())
    monkeypatch.setattr(media.VoiceHandler, "create", AsyncMock(return_value=handler))
    monkeypatch.setattr(media, "start_voice_projection", start_projection)

    await media.acs_media_stream(websocket)

    start_projection.assert_not_awaited()
    assert not hasattr(websocket.state, "tool_execution_context")
