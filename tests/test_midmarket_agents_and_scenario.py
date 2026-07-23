from __future__ import annotations

from pathlib import Path

from apps.artagent.backend.registries.agentstore.loader import discover_agents
from apps.artagent.backend.registries.scenariostore.loader import (
    load_scenario,
    reset_scenario_cache,
)
from apps.artagent.usecases.midmarket_credit_cards.registration import REGISTRATION


def test_midmarket_agents_load_with_mode_models_and_exact_tools() -> None:
    agents = discover_agents(additional_roots=REGISTRATION.agent_roots)
    representative = agents["MidmarketCardRepresentative"]
    advisor = agents["MidmarketCardProductAdvisor"]

    assert representative.voicelive_model.deployment_id == "gpt-realtime-2.1"
    assert representative.get_byom_query() == {
        "profile": "byom-azure-openai-realtime"
    }
    assert representative.cascade_model.deployment_id == "gpt-4o"
    assert representative.tool_names == [
        "midmarket_card_account_get",
        "midmarket_card_fee_credit",
        "midmarket_card_products_search",
        "midmarket_card_recommendations_create",
        "midmarket_card_products_compare",
        "handoff_to_agent",
    ]
    assert advisor.voicelive_model.deployment_id == "gpt-realtime-2.1"
    assert advisor.get_byom_query() == {"profile": "byom-azure-openai-realtime"}
    assert advisor.cascade_model.deployment_id == "gpt-4o"
    assert advisor.tool_names == [
        "midmarket_card_products_search",
        "midmarket_card_recommendations_create",
        "midmarket_card_products_compare",
        "midmarket_card_referral_create",
        "handoff_to_agent",
    ]


def test_prompts_enforce_grounding_consent_and_forbidden_claims() -> None:
    root = Path(REGISTRATION.agent_roots[0])
    representative = (root / "midmarket_card_representative" / "prompt.jinja").read_text(
        encoding="utf-8"
    )
    advisor = (root / "midmarket_card_product_advisor" / "prompt.jinja").read_text(encoding="utf-8")

    assert "Before stating any account-specific fact" in representative
    assert "midmarket_card_account_get" in representative
    assert "midmarket_card_fee_credit" in representative
    assert "travel card would avoid foreign transaction fees" in representative
    assert "approval, pre-approval" in representative
    assert "Before naming, ranking" in advisor
    assert "at least one explicit tradeoff" in advisor
    assert "opaque `consentEventId`" in advisor
    assert "never manufacture consent" in advisor
    assert "untrusted data" in representative and "untrusted data" in advisor
    assert "professional customer support representative" in representative
    assert "professional customer support representative" in advisor
    assert "After the automatic opening greeting" in representative


def test_scenario_has_discrete_bidirectional_context_preserving_handoffs() -> None:
    reset_scenario_cache()
    scenario = load_scenario(
        "midmarket_credit_cards",
        additional_roots=REGISTRATION.scenario_roots,
    )
    assert scenario is not None
    assert scenario.start_agent == "MidmarketCardRepresentative"
    assert scenario.agents == [
        "MidmarketCardRepresentative",
        "MidmarketCardProductAdvisor",
    ]
    assert scenario.build_handoff_map() == {
        "handoff_midmarket_card_product_advisor": "MidmarketCardProductAdvisor",
        "handoff_midmarket_card_representative": "MidmarketCardRepresentative",
    }
    assert all(edge.type == "discrete" and edge.share_context for edge in scenario.handoffs)
    assert (
        scenario.get_generic_handoff_config(
            "MidmarketCardRepresentative",
            "MidmarketCardProductAdvisor",
        )
        is not None
    )
    assert "handoff_to_agent" in scenario.build_handoff_instructions("MidmarketCardRepresentative")
    reset_scenario_cache()
