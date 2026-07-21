from __future__ import annotations

import asyncio
import logging

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from apps.artagent.usecases.midmarket_credit_cards.backend.api.errors import (
    MidmarketCardsApiRoute,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.observability import (
    METRIC_NAMES,
    OPERATIONS,
    observe_operation,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_metrics import (
    OpenTelemetryProjectionMetrics,
)
from utils.ml_logging import PrivacySafeLogFilter
from utils.session_context import reset_session_context, set_session_context
from utils.telemetry_decorators import ConversationTurnSpan


class RecordingMetrics:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def record(self, operation, **kwargs) -> None:
        self.calls.append({"operation": operation, **kwargs})


def test_metric_contract_uses_stable_dotted_names() -> None:
    assert set(METRIC_NAMES) == set(OPERATIONS)
    assert METRIC_NAMES["search"]["latency"] == "midmarket_cards.search.latency"
    assert METRIC_NAMES["referral"]["error"] == "midmarket_cards.referral.error.count"


def test_projection_reconnect_metrics_have_no_cursor_or_session_attributes(monkeypatch) -> None:
    calls: list[tuple[str, int, object]] = []

    class Counter:
        def __init__(self, name: str) -> None:
            self.name = name

        def add(self, amount: int, attributes=None) -> None:
            calls.append((self.name, amount, attributes))

    class Histogram:
        def record(self, value, attributes=None) -> None:
            pass

    monkeypatch.setattr(
        "apps.artagent.usecases.midmarket_credit_cards.backend.projection_metrics.LazyMeter.counter",
        lambda _self, name, _description: Counter(name),
    )
    monkeypatch.setattr(
        "apps.artagent.usecases.midmarket_credit_cards.backend.projection_metrics.LazyMeter.histogram",
        lambda _self, _name, _description, unit="ms": Histogram(),
    )
    metrics = OpenTelemetryProjectionMetrics()

    metrics.record_attach(reconnect=True)

    assert calls == [
        ("midmarket.cards.projection.attach.count", 1, None),
        ("midmarket.cards.projection.reconnect.count", 1, None),
    ]


def test_operation_observer_drops_business_attributes_and_exception_text() -> None:
    metrics = RecordingMetrics()
    canary = "CANARY-COMPANY-ACCOUNT-TRANSCRIPT-QUERY"

    with pytest.raises(RuntimeError, match=canary):
        with observe_operation(
            "search",
            metrics=metrics,
            attributes={
                "session.id": "opaque-session",
                "orchestration.mode": "voice_live",
                "account.id": canary,
                "query.text": canary,
            },
        ):
            raise RuntimeError(canary)

    assert len(metrics.calls) == 1
    assert metrics.calls[0]["outcome"] == "error"
    assert metrics.calls[0]["code"] == "internal_error"
    assert metrics.calls[0]["attributes"] == {"orchestration.mode": "voice_live"}
    assert canary not in repr(metrics.calls)
    assert "opaque-session" not in repr(metrics.calls)


@pytest.mark.asyncio
async def test_operation_observer_classifies_cancellation_without_payloads() -> None:
    metrics = RecordingMetrics()

    with pytest.raises(asyncio.CancelledError):
        with observe_operation("embedding", metrics=metrics):
            raise asyncio.CancelledError("CANARY-CANCELLED-PAYLOAD")

    assert metrics.calls[0]["outcome"] == "cancelled"
    assert metrics.calls[0]["code"] == "operation_cancelled"
    assert "CANARY" not in repr(metrics.calls)


def test_operation_observer_records_bounded_result_metadata() -> None:
    metrics = RecordingMetrics()

    with observe_operation("ranking", metrics=metrics) as operation:
        operation.set_result(result_count=0, confidence="insufficient_information")

    assert metrics.calls[0]["outcome"] == "success"
    assert metrics.calls[0]["result_count"] == 0
    assert metrics.calls[0]["confidence"] == "insufficient_information"


def test_privacy_safe_log_filter_replaces_message_and_exception_payload() -> None:
    canary = "CANARY-TRANSCRIPT-EXCEPTION-LOG"
    record = logging.LogRecord(
        "voice.runtime",
        logging.ERROR,
        __file__,
        1,
        "User transcript: %s",
        (canary,),
        (RuntimeError, RuntimeError(canary), None),
    )
    token = set_session_context(
        session_id="opaque-session",
        scenario="midmarket_credit_cards",
        capture_content=False,
    )
    try:
        assert PrivacySafeLogFilter().filter(record) is True
    finally:
        reset_session_context(token)

    assert record.getMessage() == "Privacy-safe runtime event"
    assert record.exc_info is None
    assert canary not in repr(record.__dict__)


@pytest.mark.asyncio
async def test_turn_span_content_capture_can_be_disabled() -> None:
    canary = "CANARY-VOICE-TRANSCRIPT-SPAN"

    class RecordingSpan:
        def __init__(self) -> None:
            self.attributes: dict[str, object] = {}
            self.events: list[tuple[str, dict[str, object]]] = []

        def set_attribute(self, key, value) -> None:
            self.attributes[key] = value

        def add_event(self, name, attributes=None) -> None:
            self.events.append((name, dict(attributes or {})))

    turn = ConversationTurnSpan(capture_content=False, user_intent_preview=canary)
    turn.span = RecordingSpan()
    turn.record_stt_complete(text=canary, latency_ms=10)

    serialized = repr((turn.span.attributes, turn.span.events))
    assert canary not in serialized
    assert "turn.user_intent_preview" not in turn.span.attributes
    assert turn.span.events[0][1]["stt.text_length"] == len(canary)


def test_api_failure_does_not_echo_or_log_exception_canary(caplog) -> None:
    canary = "CANARY-API-EXCEPTION-PAYLOAD"
    app = FastAPI()
    router = APIRouter(route_class=MidmarketCardsApiRoute)

    @router.get("/fails")
    async def fails() -> None:
        raise RuntimeError(canary)

    app.include_router(router)
    with caplog.at_level(logging.ERROR), TestClient(app) as client:
        response = client.get("/fails", headers={"x-correlation-id": "opaque-correlation"})

    assert response.status_code == 500
    assert response.json() == {
        "code": "internal_error",
        "message": "The request could not be completed",
        "correlationId": "opaque-correlation",
        "fieldErrors": [],
    }
    assert canary not in response.text
    assert canary not in caplog.text