from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apps.artagent.backend.api.v1.endpoints import usecases
from apps.artagent.backend.registries.agentstore.loader import discover_agents
from apps.artagent.backend.registries.scenariostore.loader import (
    _discover_scenarios,
    list_scenarios,
    reset_scenario_cache,
)
from apps.artagent.backend.registries.usecases import (
    UseCaseRegistration,
    UseCaseRegistrationError,
    validate_use_case_registrations,
)
from apps.artagent.backend.registries.usecase_index import (
    include_registered_use_case_routes,
)
from apps.artagent.usecases.midmarket_credit_cards import exposure
from apps.artagent.usecases.midmarket_credit_cards.registration import REGISTRATION


def test_packaged_midmarket_registration_declares_valid_surfaces() -> None:
    assert validate_use_case_registrations((REGISTRATION,)) == (REGISTRATION,)
    assert REGISTRATION.api_prefix == "/usecases/midmarket-credit-cards"
    assert REGISTRATION.navigation_path == "/midmarket-cards"
    assert REGISTRATION.evaluation_root.name == "evaluations"


def test_v1_router_assembles_catalog_and_registered_vertical_routes() -> None:
    api_router = APIRouter(prefix="/api/v1")
    api_router.include_router(usecases.router)
    include_registered_use_case_routes(api_router)
    app = FastAPI()
    app.include_router(api_router)
    paths = app.openapi()["paths"]

    assert "/api/v1/usecases" in paths
    assert "/api/v1/usecases/midmarket-credit-cards/sessions" in paths
    assert "/api/v1/usecases/midmarket-credit-cards/ag-ui/attach" in paths


@pytest.mark.parametrize(
    "replacement",
    [
        {"agent_roots": (Path("relative"),)},
        {"tool_modules": ("not.a.real.module",)},
        {"api_prefix": "missing-leading-slash"},
    ],
)
def test_registration_rejects_malformed_surfaces(replacement: dict) -> None:
    with pytest.raises(UseCaseRegistrationError):
        validate_use_case_registrations((replace(REGISTRATION, **replacement),))


@pytest.mark.parametrize(
    "replacement",
    [
        {},
        {"name": "another", "api_prefix": REGISTRATION.api_prefix},
        {
            "name": "another",
            "api_prefix": "/usecases/another",
            "tool_names": ("duplicate_tool",),
        },
    ],
)
def test_registration_rejects_duplicate_names_prefixes_and_tools(replacement: dict) -> None:
    first = replace(REGISTRATION, tool_names=("duplicate_tool",))
    duplicate = replace(
        REGISTRATION,
        api_router=APIRouter(),
        **replacement,
    )

    with pytest.raises(UseCaseRegistrationError):
        validate_use_case_registrations((first, duplicate))


def _write_agent(root: Path, directory: str, name: str) -> None:
    agent_directory = root / directory
    agent_directory.mkdir(parents=True)
    (agent_directory / "agent.yaml").write_text(f"name: {name}\n", encoding="utf-8")


def _write_scenario(root: Path, directory: str) -> None:
    scenario_directory = root / directory
    scenario_directory.mkdir(parents=True)
    (scenario_directory / "scenario.yaml").write_text(
        f"description: {directory}\n",
        encoding="utf-8",
    )


def test_agent_loader_merges_explicit_roots_and_rejects_duplicate_names(
    tmp_path: Path,
) -> None:
    built_in_root = tmp_path / "built-in-agents"
    explicit_root = tmp_path / "explicit-agents"
    built_in_root.mkdir()
    explicit_root.mkdir()
    _write_agent(built_in_root, "base", "BaseAgent")
    _write_agent(explicit_root, "vertical", "VerticalAgent")

    agents = discover_agents(built_in_root, additional_roots=(explicit_root,))

    assert set(agents) == {"BaseAgent", "VerticalAgent"}
    _write_agent(explicit_root, "duplicate", "baseagent")
    with pytest.raises(ValueError, match="Duplicate agent name"):
        discover_agents(built_in_root, additional_roots=(explicit_root,))


def test_scenario_loader_merges_explicit_roots_and_cache_resets(tmp_path: Path) -> None:
    explicit_root = tmp_path / "explicit-scenarios"
    explicit_root.mkdir()
    _write_scenario(explicit_root, "vertical")

    reset_scenario_cache()
    _discover_scenarios((explicit_root,))
    assert "vertical" in list_scenarios(additional_roots=(explicit_root,))

    reset_scenario_cache()
    assert "vertical" not in list_scenarios()


def test_scenario_loader_rejects_duplicate_names_across_roots(tmp_path: Path) -> None:
    first_root = tmp_path / "first-scenarios"
    second_root = tmp_path / "second-scenarios"
    first_root.mkdir()
    second_root.mkdir()
    _write_scenario(first_root, "duplicate")
    _write_scenario(second_root, "duplicate")

    reset_scenario_cache()
    with pytest.raises(ValueError, match="Duplicate scenario name"):
        _discover_scenarios((first_root, second_root))
    reset_scenario_cache()


def test_navigation_catalog_tracks_refreshable_exposure(monkeypatch: pytest.MonkeyPatch) -> None:
    app = FastAPI()
    app.include_router(usecases.router, prefix="/api/v1")

    hidden_registration = replace(REGISTRATION, is_exposed=lambda: False)
    monkeypatch.setattr(
        usecases,
        "get_use_case_registrations",
        lambda: (hidden_registration,),
    )
    with TestClient(app) as client:
        hidden = client.get("/api/v1/usecases")
    assert hidden.status_code == 200
    assert hidden.json() == {"use_cases": []}

    exposed_registration = replace(REGISTRATION, is_exposed=lambda: True)
    monkeypatch.setattr(
        usecases,
        "get_use_case_registrations",
        lambda: (exposed_registration,),
    )
    with TestClient(app) as client:
        exposed = client.get("/api/v1/usecases")
    assert exposed.status_code == 200
    assert exposed.json()["use_cases"] == [
        {
            "name": "midmarket_credit_cards",
            "display_name": "Mid-Market Commercial Cards",
            "navigation_path": "/midmarket-cards",
        }
    ]


@pytest.mark.parametrize(
    ("configured_value", "expected"),
    [("true", True), ("1", True), ("false", False), ("0", False)],
)
def test_exposure_uses_the_app_configuration_key(
    monkeypatch: pytest.MonkeyPatch,
    configured_value: str,
    expected: bool,
) -> None:
    def get_config_value(
        key: str,
        *,
        env_var_name: str,
        default: str,
    ) -> str:
        assert key == "midmarket-cards/exposed"
        assert env_var_name == "MIDMARKET_CARDS_EXPOSED"
        assert default in {"True", "False"}
        return configured_value

    monkeypatch.setattr(exposure, "get_config_value", get_config_value)

    assert exposure.is_midmarket_cards_exposed() is expected