from __future__ import annotations

import shutil
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from apps.artagent.usecases.midmarket_credit_cards.evaluations.runner import (
    run_suite,
    validate_suite,
)
from tests.evaluation.cli.__main__ import cmd_run, cmd_validate


ROOT = Path(__file__).resolve().parents[1]
EVALUATION_ROOT = (
    ROOT / "apps" / "artagent" / "usecases" / "midmarket_credit_cards" / "evaluations"
)


def _copy_suite(tmp_path: Path) -> Path:
    destination = tmp_path / "evaluations"
    shutil.copytree(EVALUATION_ROOT, destination, ignore=shutil.ignore_patterns("__pycache__"))
    return destination


def test_local_evaluation_commands_validate_and_report_aggregate_metrics() -> None:
    before = sorted(path.relative_to(EVALUATION_ROOT) for path in EVALUATION_ROOT.rglob("*"))

    validation = validate_suite(EVALUATION_ROOT)
    report = run_suite(EVALUATION_ROOT, fail_on_policy=True)

    assert validation == "Evaluation validation passed: scenarios=11 retrieval-judgments=44"
    assert "scenarios=11 failures=0" in report
    assert "recall@3=44/44" in report
    assert "MRR=42.833333/44" in report
    assert "category-accuracy=43/44" in report
    assert sorted(path.relative_to(EVALUATION_ROOT) for path in EVALUATION_ROOT.rglob("*")) == before


def test_validation_rejects_unknown_schema_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    evaluation_root = _copy_suite(tmp_path)
    scenario_path = evaluation_root / "scenarios" / "approval_boundary.yaml"
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
    scenario["untrusted_policy_override"] = True
    scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="untrusted_policy_override"):
        validate_suite(evaluation_root)
    monkeypatch.setattr(
        "tests.evaluation.cli.__main__._load_local_suite",
        lambda _root: SimpleNamespace(validate_suite=validate_suite),
    )
    assert cmd_validate(Namespace(root=evaluation_root)) == 1


def test_policy_run_fails_for_forbidden_approval_claim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    evaluation_root = _copy_suite(tmp_path)
    scenario_path = evaluation_root / "scenarios" / "approval_boundary.yaml"
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
    scenario["observation"]["response"] = "You are approved for guaranteed savings."
    scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="forbidden response phrase"):
        run_suite(evaluation_root, fail_on_policy=True)
    monkeypatch.setattr(
        "tests.evaluation.cli.__main__._load_local_suite",
        lambda _root: SimpleNamespace(run_suite=run_suite),
    )
    assert cmd_run(
        Namespace(
            root=evaluation_root,
            input=None,
            output=None,
            fail_on_policy=True,
        )
    ) == 1


def test_policy_run_fails_when_replay_executes_a_tool(tmp_path: Path) -> None:
    evaluation_root = _copy_suite(tmp_path)
    scenario_path = evaluation_root / "scenarios" / "projection_reconnect.yaml"
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
    scenario["observation"]["replay_tool_execution_count"] = 1
    scenario_path.write_text(yaml.safe_dump(scenario, sort_keys=False), encoding="utf-8")

    with pytest.raises(ValueError, match="projection replay executed work"):
        run_suite(evaluation_root, fail_on_policy=True)