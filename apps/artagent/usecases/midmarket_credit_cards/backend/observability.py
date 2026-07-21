"""Privacy-safe tracing and metrics for mid-market commercial-card operations."""

from __future__ import annotations

import asyncio
import time
from types import TracebackType
from typing import Literal, Mapping, Protocol

from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from apps.artagent.backend.voice.shared.metrics_factory import LazyMeter

OperationName = Literal[
    "account",
    "embedding",
    "search",
    "ranking",
    "recommendation",
    "tool",
    "referral",
]
Outcome = Literal["success", "error", "timeout", "cancelled"]
AttributeValue = str | bool | int | float

OPERATIONS: tuple[OperationName, ...] = (
    "account",
    "embedding",
    "search",
    "ranking",
    "recommendation",
    "tool",
    "referral",
)
METRIC_NAMES = {
    operation: {
        "latency": f"midmarket_cards.{operation}.latency",
        "count": f"midmarket_cards.{operation}.count",
        "error": f"midmarket_cards.{operation}.error.count",
        "timeout": f"midmarket_cards.{operation}.timeout.count",
        "cancellation": f"midmarket_cards.{operation}.cancellation.count",
        "result_count": f"midmarket_cards.{operation}.result_count",
        "no_result": f"midmarket_cards.{operation}.no_result.count",
        "confidence": f"midmarket_cards.{operation}.confidence.count",
    }
    for operation in OPERATIONS
}
_SAFE_METRIC_ATTRIBUTES = frozenset(
    {
        "agent.name",
        "catalog.version",
        "orchestration.mode",
        "tool.name",
    }
)
_SAFE_SPAN_ATTRIBUTES = _SAFE_METRIC_ATTRIBUTES | {
    "correlation.id",
    "session.id",
}
_TRACER = trace.get_tracer(__name__)


class OperationMetrics(Protocol):
    """Recorder contract used by operation boundaries and focused tests."""

    def record(
        self,
        operation: OperationName,
        *,
        duration_ms: float,
        outcome: Outcome,
        code: str,
        attributes: Mapping[str, AttributeValue],
        result_count: int | None,
        confidence: str | None,
    ) -> None: ...


def _allowlisted(
    attributes: Mapping[str, AttributeValue] | None,
    allowed: frozenset[str],
) -> dict[str, AttributeValue]:
    return {
        key: value
        for key, value in (attributes or {}).items()
        if key in allowed and isinstance(value, (str, bool, int, float))
    }


class OpenTelemetryOperationMetrics:
    """Record operation telemetry without identity or business payload dimensions."""

    def __init__(self) -> None:
        meter = LazyMeter("midmarket_cards.operations", version="1.0.0")
        self._latency = {}
        self._count = {}
        self._error = {}
        self._timeout = {}
        self._cancellation = {}
        self._result_count = {}
        self._no_result = {}
        self._confidence = {}
        for operation in OPERATIONS:
            names = METRIC_NAMES[operation]
            self._latency[operation] = meter.histogram(
                names["latency"],
                f"{operation} operation latency",
            )
            self._count[operation] = meter.counter(
                names["count"],
                f"{operation} operations",
            )
            self._error[operation] = meter.counter(
                names["error"],
                f"{operation} operation errors",
            )
            self._timeout[operation] = meter.counter(
                names["timeout"],
                f"{operation} operation timeouts",
            )
            self._cancellation[operation] = meter.counter(
                names["cancellation"],
                f"{operation} operation cancellations",
            )
            self._result_count[operation] = meter.histogram(
                names["result_count"],
                f"{operation} result count",
                unit="1",
            )
            self._no_result[operation] = meter.counter(
                names["no_result"],
                f"{operation} operations with no results",
            )
            self._confidence[operation] = meter.counter(
                names["confidence"],
                f"{operation} result confidence",
            )

    def record(
        self,
        operation: OperationName,
        *,
        duration_ms: float,
        outcome: Outcome,
        code: str,
        attributes: Mapping[str, AttributeValue],
        result_count: int | None,
        confidence: str | None,
    ) -> None:
        metric_attributes = {
            "outcome": outcome,
            "result.code": code,
            **_allowlisted(attributes, _SAFE_METRIC_ATTRIBUTES),
        }
        self._latency[operation].record(duration_ms, attributes=metric_attributes)
        self._count[operation].add(1, attributes=metric_attributes)
        if outcome != "success":
            self._error[operation].add(1, attributes=metric_attributes)
        if outcome == "timeout":
            self._timeout[operation].add(1, attributes=metric_attributes)
        if outcome == "cancelled":
            self._cancellation[operation].add(1, attributes=metric_attributes)
        if result_count is not None:
            self._result_count[operation].record(
                float(result_count),
                attributes=metric_attributes,
            )
            if result_count == 0:
                self._no_result[operation].add(1, attributes=metric_attributes)
        if confidence is not None:
            self._confidence[operation].add(
                1,
                attributes={**metric_attributes, "confidence": confidence},
            )


_METRICS = OpenTelemetryOperationMetrics()


def get_operation_metrics() -> OperationMetrics:
    """Return the process-level privacy-safe operation recorder."""
    return _METRICS


class ObservedOperation:
    """Trace and measure one operation without recording exception or payload text."""

    def __init__(
        self,
        operation: OperationName,
        *,
        metrics: OperationMetrics | None = None,
        attributes: Mapping[str, AttributeValue] | None = None,
    ) -> None:
        self._operation = operation
        self._metrics = metrics or get_operation_metrics()
        self._attributes = dict(attributes or {})
        self._started = 0.0
        self._span_context = None
        self._span = None
        self._outcome: Outcome = "success"
        self._code = "ok"
        self._result_count: int | None = None
        self._confidence: str | None = None

    def __enter__(self) -> ObservedOperation:
        self._started = time.perf_counter()
        span_attributes = {
            "scenario": "midmarket_credit_cards",
            **_allowlisted(self._attributes, _SAFE_SPAN_ATTRIBUTES),
        }
        self._span_context = _TRACER.start_as_current_span(
            f"midmarket_cards.{self._operation}",
            attributes=span_attributes,
            record_exception=False,
            set_status_on_exception=False,
        )
        self._span = self._span_context.__enter__()
        return self

    def set_result(
        self,
        *,
        code: str = "ok",
        result_count: int | None = None,
        confidence: str | None = None,
    ) -> None:
        """Attach bounded result metadata, never result values."""
        self._code = code
        self._result_count = result_count
        self._confidence = confidence

    def fail(self, *, code: str, outcome: Outcome = "error") -> None:
        """Set a stable failure classification before translating an exception."""
        self._code = code
        self._outcome = outcome

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> Literal[False]:
        if exc_type is not None and self._outcome == "success":
            if issubclass(exc_type, asyncio.CancelledError):
                self._outcome = "cancelled"
                self._code = "operation_cancelled"
            elif issubclass(exc_type, TimeoutError):
                self._outcome = "timeout"
                self._code = "dependency_unavailable"
            else:
                self._outcome = "error"
                self._code = str(getattr(exc_value, "code", "internal_error"))

        duration_ms = max(0.0, (time.perf_counter() - self._started) * 1000)
        metric_attributes = _allowlisted(self._attributes, _SAFE_METRIC_ATTRIBUTES)
        try:
            self._metrics.record(
                self._operation,
                duration_ms=duration_ms,
                outcome=self._outcome,
                code=self._code,
                attributes=metric_attributes,
                result_count=self._result_count,
                confidence=self._confidence,
            )
        except Exception:
            pass

        if self._span is not None:
            self._span.set_attribute("operation.outcome", self._outcome)
            self._span.set_attribute("result.code", self._code)
            if self._result_count is not None:
                self._span.set_attribute("result.count", self._result_count)
            if self._confidence is not None:
                self._span.set_attribute("confidence", self._confidence)
            status_code = StatusCode.OK if self._outcome == "success" else StatusCode.ERROR
            self._span.set_status(Status(status_code, self._code))
        if self._span_context is not None:
            self._span_context.__exit__(None, None, None)
        return False


def observe_operation(
    operation: OperationName,
    *,
    metrics: OperationMetrics | None = None,
    attributes: Mapping[str, AttributeValue] | None = None,
) -> ObservedOperation:
    """Create a privacy-safe operation observation context."""
    return ObservedOperation(operation, metrics=metrics, attributes=attributes)


__all__ = [
    "METRIC_NAMES",
    "OPERATIONS",
    "ObservedOperation",
    "OperationMetrics",
    "get_operation_metrics",
    "observe_operation",
]