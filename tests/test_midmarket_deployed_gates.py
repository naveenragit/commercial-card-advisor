from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from apps.artagent.usecases.midmarket_credit_cards.evaluations.deployed_gates import (
    DeployedGateEvidence,
    evaluate_deployed_gates,
    main,
)


REQUIRED_CHECKS = (
    "cross_owner_denied_before_read",
    "mongo_collection_enumeration_denied",
    "mongo_database_enumeration_denied",
    "replay_without_execution",
    "restart_recovery",
    "two_principal_isolation",
    "two_replica_replay",
)
REQUIRED_SINKS = (
    "application_insights",
    "evaluation_artifacts",
    "log_analytics",
    "persistence_exports",
    "postcall_exports",
    "seed_output",
)


def _evidence(tmp_path: Path) -> dict[str, object]:
    sinks = []
    for sink in REQUIRED_SINKS:
        path = tmp_path / sink
        path.mkdir()
        (path / "export.json").write_text('{"status":"safe"}', encoding="utf-8")
        sinks.append({"sink": sink, "path": str(path)})
    samples = [{"durationMs": 100.0, "outcome": "success"} for _ in range(100)]
    cold = [{"durationMs": 900.0, "outcome": "success"}]
    return {
        "schemaVersion": 1,
        "metadata": {
            "azdEnvironment": "poc",
            "azureRegion": "eastus2",
            "gitCommit": "0123456789abcdef",
            "backendImage": "registry.example/backend@sha256:abc",
            "frontendImage": "registry.example/frontend@sha256:def",
            "datasetVersion": "1.0.0",
            "catalogVersion": "1.0.0",
            "judgmentVersion": "1.0.0",
            "embeddingDeployment": "text-embedding-3-large",
            "modelDeployments": ["gpt-realtime", "gpt-4.1"],
            "startedAt": "2026-07-11T12:00:00Z",
            "completedAt": "2026-07-11T12:30:00Z",
            "expectedConcurrency": 2,
            "warmupRequestsPerOperation": 10,
            "observedPrincipalCount": 2,
            "observedReplicaCount": 2,
        },
        "latency": {
            "search": {
                "sourceMetric": "midmarket_cards.search.latency",
                "boundary": "Azure AI Search request only",
                "warmSamples": samples,
                "coldStartSamples": cold,
            },
            "recommendation": {
                "sourceMetric": "midmarket_cards.recommendation.latency",
                "boundary": "Account read through recommendation persistence",
                "warmSamples": samples,
                "coldStartSamples": cold,
            },
            "projection": {
                "sourceMetric": "browser.projection.append_to_receive.latency",
                "boundary": "Retained append timestamp through browser receipt",
                "warmSamples": samples,
                "coldStartSamples": cold,
            },
        },
        "securityChecks": [
            {
                "checkId": check_id,
                "passed": 2,
                "attempted": 2,
                "evidenceIds": [f"trace-{check_id}-1", f"trace-{check_id}-2"],
            }
            for check_id in REQUIRED_CHECKS
        ],
        "artifactSinks": sinks,
    }


def test_deployed_gates_pass_complete_warm_security_and_privacy_evidence(
    tmp_path: Path,
) -> None:
    evidence = DeployedGateEvidence.model_validate(_evidence(tmp_path))

    report = evaluate_deployed_gates(
        evidence,
        canaries=["PRIVATE-CANARY"],
        generated_at=datetime(2026, 7, 11, 13, tzinfo=timezone.utc),
    )

    assert report.passed is True
    assert report.failures == []
    assert report.operations["search"].measured_requests == 100
    assert report.operations["search"].p95_ms == 100.0
    assert report.operations["search"].cold_start_requests == 1
    assert report.operations["search"].cold_start_p95_ms == 900.0
    assert report.privacy.sinks_scanned == 6


def test_deployed_gates_fail_closed_without_leaking_canary(tmp_path: Path) -> None:
    payload = _evidence(tmp_path)
    payload["latency"]["projection"]["warmSamples"] = payload["latency"]["projection"][
        "warmSamples"
    ][:99]
    payload["securityChecks"][1]["passed"] = 1
    canary = "PRIVATE-CANARY-DO-NOT-REPORT"
    (tmp_path / "log_analytics" / "export.json").write_text(canary, encoding="utf-8")
    evidence = DeployedGateEvidence.model_validate(payload)

    report = evaluate_deployed_gates(
        evidence,
        canaries=[canary],
        generated_at=datetime(2026, 7, 11, 13, tzinfo=timezone.utc),
    )

    assert report.passed is False
    assert "projection_performance_gate_failed" in report.failures
    assert "mongo_collection_enumeration_denied_failed" in report.failures
    assert "privacy_canary_gate_failed" in report.failures
    assert canary not in report.model_dump_json()


def test_deployed_gate_cli_writes_machine_readable_report(tmp_path: Path) -> None:
    evidence_path = tmp_path / "evidence.json"
    output_path = tmp_path / "report.json"
    evidence_path.write_text(json.dumps(_evidence(tmp_path)), encoding="utf-8")

    exit_code = main(
        [
            "--evidence",
            str(evidence_path),
            "--output",
            str(output_path),
            "--canary",
            "PRIVATE-CANARY",
        ]
    )

    assert exit_code == 0
    report = json.loads(output_path.read_text(encoding="utf-8"))
    assert report["passed"] is True
    assert report["operations"]["search"]["measuredRequests"] == 100
    assert report["privacy"] == {
        "canariesScanned": 1,
        "findings": 0,
        "passed": True,
        "sinksScanned": 6,
    }