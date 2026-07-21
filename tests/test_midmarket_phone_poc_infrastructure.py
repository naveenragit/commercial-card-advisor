"""Infrastructure contracts for the standalone commercial-card advisor."""

from __future__ import annotations

import re
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
TERRAFORM = ROOT / "infra" / "terraform"
CONTROLLER = (
    ROOT / "devops" / "scripts" / "azd" / "helpers" / "commercial-card-advisor.sh"
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _terraform_source() -> str:
    return "\n".join(_read(path) for path in sorted(TERRAFORM.glob("*.tf")))


def test_standalone_azd_project_deploys_backend_and_browser() -> None:
    config = yaml.safe_load(_read(ROOT / "azure.yaml"))

    assert config["name"] == "commercial-card-advisor"
    assert config["infra"] == {"provider": "terraform", "path": "./infra/terraform"}
    assert set(config["services"]) == {"rtaudio-server", "midmarket-cards"}
    assert config["services"]["rtaudio-server"]["project"] == "."
    assert config["services"]["rtaudio-server"]["docker"]["path"] == (
        "./apps/artagent/backend/Dockerfile"
    )
    assert config["services"]["midmarket-cards"]["project"] == (
        "apps/artagent/usecases/midmarket_credit_cards"
    )
    assert config["services"]["midmarket-cards"]["docker"]["path"] == (
        "./frontend/Dockerfile"
    )
    assert config["hooks"]["preprovision"]["continueOnError"] is False
    assert config["hooks"]["postdeploy"]["continueOnError"] is False


def test_standalone_controller_maps_azd_environment_to_terraform_inputs() -> None:
    controller = _read(CONTROLLER)

    assert 'azd env set TF_VAR_environment_name "$environment"' in controller
    assert 'azd env set TF_VAR_location "$location"' in controller
    assert 'azd env set TF_VAR_acs_data_location "$acs_data_location"' in controller
    assert 'azd env set TF_VAR_acs_source_phone_number "$phone"' in controller


def test_phone_poc_uses_the_minimum_stateful_and_compute_shape() -> None:
    source = _terraform_source()

    assert len(re.findall(r'resource "azurerm_container_app" ', source)) == 2
    assert 'sku                           = "Basic"' in source
    assert 'sku                           = "basic"' in source
    assert "replica_count                 = 1" in source
    assert "partition_count               = 1" in source
    assert 'tier = "M10"' in source
    assert "sizeGb = 32" in source
    assert 'highAvailability  = "Disabled"' in source
    assert 'name = "Balanced_B0"' in source
    assert "min_replicas = 1" in source
    assert "max_replicas = 1" in source


def test_phone_poc_backend_name_fits_azure_container_app_limit() -> None:
    source = _read(TERRAFORM / "main.tf")

    assert 'backend        = "ca-cards-${local.token}"' in source
    assert len("ca-cards-" + ("x" * 8)) <= 32


def test_standalone_deployment_retains_only_required_deployments_and_services() -> None:
    source = _terraform_source()
    deployment_names = set(
        re.findall(r'resource "azurerm_cognitive_deployment" "([^"]+)"', source)
    )

    assert deployment_names == {"chat", "embedding"}
    assert 'name    = "gpt-4o"' in source
    assert 'name    = "text-embedding-3-large"' in source

    excluded_resources = {
        "azurerm_application_insights",
        "azurerm_app_configuration",
        "azurerm_email_communication_service",
        "azurerm_key_vault",
        "azurerm_log_analytics_workspace",
        "azurerm_storage_account",
    }
    for resource_type in excluded_resources:
        assert f'resource "{resource_type}"' not in source

    assert "gpt-4o-transcribe" not in source
    assert 'name  = "AZURE_VOICELIVE_MODEL"' in source
    assert 'value = "gpt-realtime-1.5"' in source
    assert "cardapi-mcp" not in source
    assert "rtaudio-client" not in source


def test_standalone_backend_is_bound_to_cards_and_managed_identity() -> None:
    source = _read(TERRAFORM / "containers.tf")

    expected_values = {
        "AGENT_SCENARIO": "midmarket_credit_cards",
        "MIDMARKET_CARDS_REGISTERED": "true",
        "MIDMARKET_CARDS_EXPOSED": "true",
        "MIDMARKET_CARDS_PHONE_POC": "true",
        "ACS_AUTH_MODE": "entra",
        "ACS_STREAMING_MODE": "voice_live",
        "ENABLE_ACS_CALL_RECORDING": "false",
        "MCP_ENABLED_SERVERS": "",
    }
    for name, value in expected_values.items():
        assert re.search(
            rf'name\s+=\s+"{re.escape(name)}"\s+value\s+=\s+"{re.escape(value)}"',
            source,
        )

    assert 'name  = "AZURE_CLIENT_ID"' in source
    assert 'name  = "AZURE_VOICELIVE_ENDPOINT"' in source
    assert 'name  = "AZURE_VOICELIVE_MODEL"' in source
    assert 'name  = "USE_DEFAULT_CREDENTIAL"' in source
    assert 'name  = "VOICELIVE_WARMUP_ENABLED"' in source
    assert 'name  = "REDIS_USER_NAME"' in source
    assert 'name  = "AZURE_COSMOS_CONNECTION_STRING"' in source
    assert 'authMechanism=MONGODB-OIDC' in source
    assert 'name        = "MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY"' in source
    assert 'secret_name = "cards-signing-key"' in source
    assert 'value = "midmarket-card-products-v2"' in source


def test_phone_poc_browser_is_bound_to_backend_and_shared_capability() -> None:
    source = _read(TERRAFORM / "containers.tf")

    assert 'resource "azurerm_container_app" "frontend"' in source
    assert 'name  = "BACKEND_ORIGIN"' in source
    assert "value = local.backend_url" in source
    assert 'name        = "MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY"' in source
    assert 'secret_name = "cards-signing-key"' in source
    assert 'name  = "MIDMARKET_CARDS_POC_IDENTITY_ENABLED"' in source


def test_incoming_call_subscription_is_deferred_until_backend_is_live() -> None:
    terraform = _terraform_source()
    controller = _read(CONTROLLER)
    routes = _read(ROOT / "apps" / "artagent" / "backend" / "api" / "v1" / "endpoints" / "calls.py")

    assert "azurerm_eventgrid_system_topic_event_subscription" not in terraform
    assert '"/answer"' in routes
    assert '--endpoint "${backend_url%/}/api/v1/calls/answer"' in controller
    assert "--included-event-types Microsoft.Communication.IncomingCall" in controller

    update = controller.index("az containerapp update")
    health = controller.index('wait_for_health "$backend_url"')
    seed = controller.index('bash "$SEED_HELPER"')
    subscribe = controller.index("az eventgrid system-topic event-subscription update")
    assert update < health < seed < subscribe

    assert "event-subscription show" in controller
    assert "az eventgrid system-topic event-subscription create" in controller
    assert 'azd env get-value "$1" --cwd "$PROJECT_ROOT"' in controller
    assert 'cd "$PROJECT_ROOT"' in controller
    assert 'export PYTHONPATH="$REPOSITORY_ROOT${PYTHONPATH:+:$PYTHONPATH}"' in controller


def test_phone_poc_controller_fails_closed_without_a_number() -> None:
    controller = _read(CONTROLLER)

    assert '[[ ! "$phone" =~ ^\\+[1-9][0-9]{9,14}$ ]]' in controller
    assert 'azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"' in controller
    assert "azd provision" in controller
    assert "azd deploy rtaudio-server" in controller