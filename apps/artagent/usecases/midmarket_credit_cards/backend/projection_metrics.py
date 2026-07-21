"""Payload-free OpenTelemetry metrics for retained projection delivery."""

from __future__ import annotations

from typing import Protocol

from apps.artagent.backend.voice.shared.metrics_factory import LazyMeter


class ProjectionMetrics(Protocol):
    def record_attach(self, *, reconnect: bool) -> None: ...

    def record_append(self, event_type: str) -> None: ...

    def record_replay(self, count: int) -> None: ...

    def record_gap(self) -> None: ...

    def record_lag(self, lag_seconds: int) -> None: ...


class OpenTelemetryProjectionMetrics:
    """Record counts and lag without session IDs or event payload values."""

    def __init__(self) -> None:
        meter = LazyMeter("midmarket.cards.projection", version="1.0.0")
        self._append = meter.counter(
            "midmarket.cards.projection.append.count",
            "Retained projection events persisted",
        )
        self._replay = meter.counter(
            "midmarket.cards.projection.replay.count",
            "Retained projection events replayed",
        )
        self._gap = meter.counter(
            "midmarket.cards.projection.gap.count",
            "Projection cursor gaps requiring a snapshot",
        )
        self._lag = meter.histogram(
            "midmarket.cards.projection.lag",
            "Age of a replayed projection event",
            unit="s",
        )
        self._attach = meter.counter(
            "midmarket.cards.projection.attach.count",
            "Authorized projection stream attachments",
        )
        self._reconnect = meter.counter(
            "midmarket.cards.projection.reconnect.count",
            "Authorized projection stream reattachments with a cursor",
        )

    def record_attach(self, *, reconnect: bool) -> None:
        self._attach.add(1)
        if reconnect:
            self._reconnect.add(1)

    def record_append(self, event_type: str) -> None:
        self._append.add(1, attributes={"event.type": event_type})

    def record_replay(self, count: int) -> None:
        self._replay.add(count)

    def record_gap(self) -> None:
        self._gap.add(1)

    def record_lag(self, lag_seconds: int) -> None:
        self._lag.record(float(lag_seconds))


_METRICS = OpenTelemetryProjectionMetrics()


def get_projection_metrics() -> ProjectionMetrics:
    return _METRICS


__all__ = ["ProjectionMetrics", "get_projection_metrics"]