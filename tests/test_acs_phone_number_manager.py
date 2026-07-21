"""Safety contracts for the ACS phone-number management helper."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "devops/scripts/azd/helpers/acs_phone_number_manager.py"


def _load_helper():
    specification = importlib.util.spec_from_file_location("acs_phone_number_manager", HELPER)
    assert specification is not None
    assert specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class _CompletedPoller:
    def __init__(self, result=None) -> None:
        self._result = result

    def result(self):
        return self._result

    def status(self) -> str:
        return "Succeeded"


def test_search_reserves_without_purchasing(monkeypatch, capsys) -> None:
    helper = _load_helper()
    monkeypatch.setattr(
        helper,
        "PhoneNumberCapabilities",
        lambda **values: values,
        raising=False,
    )
    monkeypatch.setattr(
        helper,
        "PhoneNumberCapabilityType",
        SimpleNamespace(INBOUND_OUTBOUND="inboundOutbound", NONE="none"),
        raising=False,
    )
    monkeypatch.setattr(
        helper,
        "PhoneNumberType",
        SimpleNamespace(TOLL_FREE="tollFree", GEOGRAPHIC="geographic"),
        raising=False,
    )
    monkeypatch.setattr(
        helper,
        "PhoneNumberAssignmentType",
        SimpleNamespace(APPLICATION="application"),
        raising=False,
    )

    class SearchOnlyClient:
        def begin_search_available_phone_numbers(self, *args, **kwargs):
            assert args == ("US", "tollFree", "application", {
                "calling": "inboundOutbound",
                "sms": "none",
            })
            assert kwargs == {"area_code": "833", "polling": True}
            result = SimpleNamespace(search_id="search-123", phone_numbers=["+18335550100"])
            return _CompletedPoller(result)

    arguments = SimpleNamespace(
        country_code="US",
        area_code="833",
        phone_number_type="TOLL_FREE",
    )
    helper.search_phone_numbers(SearchOnlyClient(), arguments)

    output = capsys.readouterr().out
    assert "Search id: search-123" in output
    assert "+18335550100" in output


def test_purchase_uses_reviewed_search_and_non_resale_acknowledgement() -> None:
    helper = _load_helper()

    class PurchaseClient:
        def begin_purchase_phone_numbers(self, search_id: str, **kwargs):
            assert search_id == "search-123"
            assert kwargs == {"agree_to_not_resell": True, "polling": True}
            return _CompletedPoller()

    helper.purchase_phone_numbers(PurchaseClient(), "search-123")


def test_purchase_cli_requires_acknowledgement_before_sdk_loading() -> None:
    result = subprocess.run(
        [sys.executable, str(HELPER), "purchase", "search-123"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "--agree-to-not-resell" in result.stderr
    assert "require azure-communication-phonenumbers" not in result.stderr