"""Validate deployed performance, isolation, and privacy release evidence."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from apps.artagent.usecases.midmarket_credit_cards.backend.privacy_scan import (
    scan_canaries,
)

_MINIMUM_WARM_SAMPLES = 100
_REQUIRED_SECURITY_CHECKS = frozenset(
    {
        "cross_owner_denied_before_read",
        "mongo_collection_enumeration_denied",
        "mongo_database_enumeration_denied",
        "replay_without_execution",
        "restart_recovery",
        "two_principal_isolation",
        "two_replica_replay",
    }
)
_REQUIRED_SINKS = frozenset(
    {
        "application_insights",
        "evaluation_artifacts",
        "log_analytics",
        "persistence_exports",
        "postcall_exports",
        "seed_output",
    }
)
OpaqueEvidenceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9._:-]{3,160}$")]


def _to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class EvidenceModel(BaseModel):
    """Strict camel-case base for deployed evidence and reports."""

    model_config = ConfigDict(
        alias_generator=_to_camel,
        extra="forbid",
        populate_by_name=True,
        str_strip_whitespace=True,
    )


class DeploymentMetadata(EvidenceModel):
    azd_environment: str = Field(min_length=1, max_length=80)
    azure_region: str = Field(pattern=r"^[a-z0-9-]{2,40}$")
    git_commit: str = Field(pattern=r"^[0-9a-f]{7,40}$")
    backend_image: str = Field(min_length=3, max_length=500)
    frontend_image: str = Field(min_length=3, max_length=500)
    dataset_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    catalog_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    judgment_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    embedding_deployment: str = Field(min_length=1, max_length=128)
    model_deployments: list[str] = Field(min_length=1, max_length=8)
    started_at: datetime
    completed_at: datetime
    expected_concurrency: int = Field(ge=1, le=1_000)
    warmup_requests_per_operation: int = Field(ge=1, le=10_000)
    observed_principal_count: int = Field(ge=1, le=100)
    observed_replica_count: int = Field(ge=1, le=100)

    @model_validator(mode="after")
    def validate_window(self) -> "DeploymentMetadata":
        if self.completed_at <= self.started_at:
            raise ValueError("Deployment evidence window must have positive duration")
        if len(self.model_deployments) != len(set(self.model_deployments)):
            raise ValueError("Model deployment names must be unique")
        return self


class LatencySample(EvidenceModel):
    duration_ms: float = Field(ge=0, le=3_600_000)
    outcome: Literal["success", "error", "timeout", "cancelled"]


class OperationEvidence(EvidenceModel):
    source_metric: str = Field(min_length=3, max_length=160)
    boundary: str = Field(min_length=10, max_length=300)
    warm_samples: list[LatencySample] = Field(min_length=1, max_length=100_000)
    cold_start_samples: list[LatencySample] = Field(default_factory=list, max_length=10_000)


class LatencyEvidence(EvidenceModel):
    search: OperationEvidence
    recommendation: OperationEvidence
    projection: OperationEvidence


class SecurityCheck(EvidenceModel):
    check_id: str = Field(pattern=r"^[a-z][a-z0-9_]{2,80}$")
    passed: int = Field(ge=0)
    attempted: int = Field(ge=1)
    evidence_ids: list[OpaqueEvidenceId] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_counts(self) -> "SecurityCheck":
        if self.passed > self.attempted:
            raise ValueError("Passed security checks cannot exceed attempts")
        if len(self.evidence_ids) != len(set(self.evidence_ids)):
            raise ValueError("Security evidence identifiers must be unique")
        return self


class ArtifactSink(EvidenceModel):
    sink: Literal[
        "application_insights",
        "evaluation_artifacts",
        "log_analytics",
        "persistence_exports",
        "postcall_exports",
        "seed_output",
    ]
    path: Path


class DeployedGateEvidence(EvidenceModel):
    schema_version: Literal[1]
    metadata: DeploymentMetadata
    latency: LatencyEvidence
    security_checks: list[SecurityCheck] = Field(min_length=1, max_length=40)
    artifact_sinks: list[ArtifactSink] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_completeness(self) -> "DeployedGateEvidence":
        check_ids = [check.check_id for check in self.security_checks]
        if len(check_ids) != len(set(check_ids)):
            raise ValueError("Security check identifiers must be unique")
        missing_checks = _REQUIRED_SECURITY_CHECKS - set(check_ids)
        if missing_checks:
            raise ValueError(f"Security evidence is missing checks: {sorted(missing_checks)}")
        sink_names = [artifact.sink for artifact in self.artifact_sinks]
        if len(sink_names) != len(set(sink_names)):
            raise ValueError("Artifact sink identifiers must be unique")
        missing_sinks = _REQUIRED_SINKS - set(sink_names)
        if missing_sinks:
            raise ValueError(f"Privacy evidence is missing sinks: {sorted(missing_sinks)}")
        return self


class OperationResult(EvidenceModel):
    source_metric: str
    boundary: str
    threshold_ms: float
    warmup_requests: int
    measured_requests: int
    successful_requests: int
    p50_ms: float | None
    p95_ms: float | None
    cold_start_requests: int
    cold_start_p95_ms: float | None
    passed: bool


class SecurityResult(EvidenceModel):
    check_id: str
    passed: int
    attempted: int
    evidence_ids: list[OpaqueEvidenceId]
    gate_passed: bool


class PrivacyResult(EvidenceModel):
    sinks_scanned: int
    canaries_scanned: int
    findings: int
    passed: bool


class DeployedGateReport(EvidenceModel):
    schema_version: Literal[1] = 1
    generated_at: datetime
    metadata: DeploymentMetadata
    operations: dict[str, OperationResult]
    security: list[SecurityResult]
    privacy: PrivacyResult
    failures: list[str]
    passed: bool


_THRESHOLDS_MS = {
    "search": 500.0,
    "recommendation": 750.0,
    "projection": 250.0,
}


def _percentile(values: Sequence[float], percentile: float) -> float | None:
    """Return a nearest-rank percentile without interpolating observed samples."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(percentile * len(ordered)))
    return round(ordered[rank - 1], 3)


def _operation_result(
    name: str,
    evidence: OperationEvidence,
    *,
    warmup_requests: int,
) -> OperationResult:
    successful = [
        sample.duration_ms for sample in evidence.warm_samples if sample.outcome == "success"
    ]
    cold_successful = [
        sample.duration_ms
        for sample in evidence.cold_start_samples
        if sample.outcome == "success"
    ]
    p95 = _percentile(successful, 0.95)
    threshold = _THRESHOLDS_MS[name]
    measured = len(evidence.warm_samples)
    passed = (
        measured >= _MINIMUM_WARM_SAMPLES
        and len(successful) == measured
        and p95 is not None
        and p95 < threshold
    )
    return OperationResult(
        source_metric=evidence.source_metric,
        boundary=evidence.boundary,
        threshold_ms=threshold,
        warmup_requests=warmup_requests,
        measured_requests=measured,
        successful_requests=len(successful),
        p50_ms=_percentile(successful, 0.50),
        p95_ms=p95,
        cold_start_requests=len(evidence.cold_start_samples),
        cold_start_p95_ms=_percentile(cold_successful, 0.95),
        passed=passed,
    )


def evaluate_deployed_gates(
    evidence: DeployedGateEvidence,
    *,
    canaries: Sequence[str],
    generated_at: datetime,
) -> DeployedGateReport:
    """Evaluate release gates without retaining canary or business payload values."""
    if not canaries or any(not canary for canary in canaries):
        raise ValueError("At least one non-empty privacy canary is required")
    operations = {
        name: _operation_result(
            name,
            getattr(evidence.latency, name),
            warmup_requests=evidence.metadata.warmup_requests_per_operation,
        )
        for name in _THRESHOLDS_MS
    }
    security = [
        SecurityResult(
            check_id=check.check_id,
            passed=check.passed,
            attempted=check.attempted,
            evidence_ids=check.evidence_ids,
            gate_passed=check.passed == check.attempted,
        )
        for check in sorted(evidence.security_checks, key=lambda item: item.check_id)
    ]
    findings = scan_canaries(
        [artifact.path for artifact in evidence.artifact_sinks],
        canaries,
    )
    privacy = PrivacyResult(
        sinks_scanned=len(evidence.artifact_sinks),
        canaries_scanned=len(canaries),
        findings=len(findings),
        passed=not findings,
    )
    failures = [
        f"{name}_performance_gate_failed"
        for name, result in operations.items()
        if not result.passed
    ]
    failures.extend(
        f"{result.check_id}_failed" for result in security if not result.gate_passed
    )
    if evidence.metadata.observed_principal_count < 2:
        failures.append("two_principals_not_observed")
    if evidence.metadata.observed_replica_count < 2:
        failures.append("two_replicas_not_observed")
    if not privacy.passed:
        failures.append("privacy_canary_gate_failed")
    return DeployedGateReport(
        generated_at=generated_at,
        metadata=evidence.metadata,
        operations=operations,
        security=security,
        privacy=privacy,
        failures=failures,
        passed=not failures,
    )


def _load_evidence(path: Path) -> DeployedGateEvidence:
    try:
        return DeployedGateEvidence.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError("Deployed evidence file could not be read") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evaluate deployed mid-market cards performance and security evidence.",
    )
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--canary", action="append", required=True, dest="canaries")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Write a payload-free report and fail when any deployed release gate fails."""
    arguments = _parser().parse_args(argv)
    try:
        evidence = _load_evidence(arguments.evidence)
        report = evaluate_deployed_gates(
            evidence,
            canaries=arguments.canaries,
            generated_at=datetime.now(timezone.utc),
        )
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(
            json.dumps(report.model_dump(mode="json", by_alias=True), indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError) as exc:
        print(f"Deployed gate evaluation could not be completed: {type(exc).__name__}", file=sys.stderr)
        return 2
    print(
        f"Deployed gates {'passed' if report.passed else 'failed'}: "
        f"operations={len(report.operations)} security={len(report.security)} "
        f"privacy-findings={report.privacy.findings}"
    )
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = [
    "DeployedGateEvidence",
    "DeployedGateReport",
    "evaluate_deployed_gates",
    "main",
]