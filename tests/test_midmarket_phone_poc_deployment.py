"""Executable contracts for the standalone deployment controller."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = Path("devops/scripts/azd/helpers/commercial-card-advisor.sh")


def _bash_executable() -> str:
    if os.name == "nt":
        git_bash = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git/bin/bash.exe"
        if git_bash.is_file():
            return str(git_bash)
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("Bash is unavailable")
    return bash


def _bash_path(path: Path) -> str:
    resolved = path.resolve()
    if os.name != "nt":
        return resolved.as_posix()
    drive = resolved.drive.rstrip(":").lower()
    remainder = resolved.as_posix().split(":", maxsplit=1)[1]
    return f"/{drive}{remainder}"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.fixture
def fake_phone_poc_commands(tmp_path: Path) -> tuple[Path, Path, Path]:
    binary_directory = tmp_path / "bin"
    binary_directory.mkdir()
    call_log = tmp_path / "calls.log"
    seed_helper = tmp_path / "seed.sh"

    _write_executable(
        binary_directory / "azd",
        """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1 $2" == "env get-value" ]]; then
    case "$3" in
        AZURE_ENV_NAME) printf '%s' 'phone-test' ;;
        AZURE_LOCATION) printf '%s' 'eastus2' ;;
        ACS_DATA_LOCATION) printf '%s' 'United States' ;;
        ACS_SOURCE_PHONE_NUMBER)
            [[ "${FAKE_PHONE_LOOKUP_FAIL:-false}" == 'true' ]] && exit 1
            printf '%s' "${FAKE_PHONE:-}"
            ;;
        AZURE_RESOURCE_GROUP) printf '%s' 'rg-phone-test' ;;
        BACKEND_CONTAINER_APP_NAME) printf '%s' 'ca-phone-test' ;;
        BACKEND_CONTAINER_APP_URL) printf '%s' 'https://phone.example.test' ;;
        ACS_RESOURCE_ID) printf '%s' '/subscriptions/test/resourceGroups/rg-phone-test/providers/Microsoft.Communication/communicationServices/acs-phone-test' ;;
        ACS_EVENTGRID_SYSTEM_TOPIC) printf '%s' 'eg-phone-test' ;;
        *) printf '%s' '' ;;
    esac
elif [[ "$1 $2" == "env set" ]]; then
    printf 'azd-set:%s=%s\n' "$3" "$4" >> "$CALL_LOG"
else
    exit 2
fi
""",
    )
    _write_executable(
        binary_directory / "az",
        """#!/usr/bin/env bash
set -euo pipefail
command="$*"
if [[ "$command" == containerapp\ update* ]]; then
    printf 'container-update:%s\n' "$command" >> "$CALL_LOG"
elif [[ "$command" == eventgrid\ system-topic\ event-subscription\ show* ]]; then
    printf '%s\n' 'eventgrid-show' >> "$CALL_LOG"
    [[ "${FAKE_EVENT_SUBSCRIPTION_EXISTS:-false}" == 'true' ]]
elif [[ "$command" == eventgrid\ system-topic\ event-subscription\ create* ]]; then
    printf 'eventgrid-create:%s\n' "$command" >> "$CALL_LOG"
elif [[ "$command" == eventgrid\ system-topic\ event-subscription\ update* ]]; then
    printf 'eventgrid-update:%s\n' "$command" >> "$CALL_LOG"
else
    printf 'unexpected-az:%s\n' "$command" >> "$CALL_LOG"
    exit 2
fi
""",
    )
    _write_executable(
        binary_directory / "curl",
        """#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' 'health' >> "$CALL_LOG"
printf '%s' "${FAKE_HEALTH_STATUS:-200}"
""",
    )
    _write_executable(
        seed_helper,
        """#!/usr/bin/env bash
set -euo pipefail
if [[ "$*" == *'--verify-only'* ]]; then
    printf '%s\n' 'verify' >> "$CALL_LOG"
else
    printf '%s\n' 'seed' >> "$CALL_LOG"
fi
""",
    )
    return binary_directory, call_log, seed_helper


def _run_stage(
    stage: str,
    fixture: tuple[Path, Path, Path],
    *,
    phone: str = "",
    phone_lookup_fails: bool = False,
    event_subscription_exists: bool = False,
) -> subprocess.CompletedProcess[str]:
    binary_directory, call_log, seed_helper = fixture
    environment = os.environ.copy()
    environment.update(
        {
            "PATH": f"{_bash_path(binary_directory)}:{environment.get('PATH', '')}",
            "CALL_LOG": _bash_path(call_log),
            "FAKE_PHONE": phone,
            "FAKE_PHONE_LOOKUP_FAIL": str(phone_lookup_fails).lower(),
            "FAKE_EVENT_SUBSCRIPTION_EXISTS": str(event_subscription_exists).lower(),
            "COMMERCIAL_CARD_ADVISOR_SEED_HELPER": _bash_path(seed_helper),
            "CURL": _bash_path(binary_directory / "curl"),
        }
    )
    return subprocess.run(
        [_bash_executable(), CONTROLLER.as_posix(), stage],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def _calls(call_log: Path) -> list[str]:
    if not call_log.exists():
        return []
    return call_log.read_text(encoding="utf-8").splitlines()


def test_preprovision_maps_azd_values_to_poc_terraform(
    fake_phone_poc_commands: tuple[Path, Path, Path],
) -> None:
    result = _run_stage("preprovision", fake_phone_poc_commands, phone="+12065550100")

    assert result.returncode == 0, result.stderr
    assert _calls(fake_phone_poc_commands[1]) == [
        "azd-set:TF_VAR_environment_name=phone-test",
        "azd-set:TF_VAR_location=eastus2",
        "azd-set:TF_VAR_acs_data_location=United States",
        "azd-set:TF_VAR_acs_source_phone_number=+12065550100",
        "azd-set:MIDMARKET_CARDS_DATA_ENVIRONMENT=poc",
    ]


def test_preprovision_maps_failed_optional_phone_lookup_to_empty_value(
    fake_phone_poc_commands: tuple[Path, Path, Path],
) -> None:
    result = _run_stage(
        "preprovision",
        fake_phone_poc_commands,
        phone_lookup_fails=True,
    )

    assert result.returncode == 0, result.stderr
    assert "azd-set:TF_VAR_acs_source_phone_number=" in _calls(
        fake_phone_poc_commands[1]
    )


def test_postdeploy_fails_before_mutation_without_phone_number(
    fake_phone_poc_commands: tuple[Path, Path, Path],
) -> None:
    result = _run_stage("postdeploy", fake_phone_poc_commands)

    assert result.returncode == 1
    assert "phone number is required" in result.stderr
    assert 'azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"' in result.stderr
    assert _calls(fake_phone_poc_commands[1]) == []


@pytest.mark.parametrize(
    ("event_subscription_exists", "expected_operation"),
    [(False, "eventgrid-create:"), (True, "eventgrid-update:")],
)
def test_postdeploy_orders_revision_seed_verification_and_subscription(
    fake_phone_poc_commands: tuple[Path, Path, Path],
    event_subscription_exists: bool,
    expected_operation: str,
) -> None:
    result = _run_stage(
        "postdeploy",
        fake_phone_poc_commands,
        phone="+12065550100",
        event_subscription_exists=event_subscription_exists,
    )

    assert result.returncode == 0, result.stderr
    calls = _calls(fake_phone_poc_commands[1])
    assert [call.split(":", maxsplit=1)[0] for call in calls] == [
        "container-update",
        "health",
        "seed",
        "verify",
        "eventgrid-show",
        expected_operation.rstrip(":"),
    ]
    subscription = next(call for call in calls if call.startswith(expected_operation))
    assert "--endpoint https://phone.example.test/api/v1/calls/answer" in subscription
    assert "--included-event-types Microsoft.Communication.IncomingCall" in subscription
    if event_subscription_exists:
        assert "--max-delivery-attempts" not in subscription
        assert "--event-ttl" not in subscription
    else:
        assert "--max-delivery-attempts 5" in subscription
        assert "--event-ttl 1440" in subscription
    assert "Commercial Card Advisor ready: call +12065550100" in result.stdout