from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    DATA_ROOT,
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    AccountRankingSignals,
    CommercialCardAccountProfile,
    CommercialCardNeeds,
    CommercialCardProduct,
    ConsentEvent,
    Money,
    ProjectionContract,
    RecommendationSet,
    ReferralRecord,
    to_ranking_signals,
)
from pydantic import ValidationError


def account_payload() -> dict:
    return {
        "schemaVersion": 1,
        "tenantId": "tenant_demo",
        "subjectId": "subject_demo",
        "accountId": "account_demo",
        "companyId": "company_demo",
        "companyName": "Clearly Synthetic Components",
        "synthetic": True,
        "industry": "Synthetic manufacturing",
        "headquartersRegion": "Test Region One",
        "annualRevenueBand": "25m_50m",
        "employeeCountBand": "100_249",
        "yearsInBusinessBand": "10_19",
        "relationshipStatus": "established",
        "accountStatus": "active",
        "delinquencyStatus": "current",
        "aggregateCreditLimit": {"amount": "100000.00", "currency": "USD"},
        "aggregateCurrentBalance": {"amount": "25000.00", "currency": "USD"},
        "aggregateAvailableCredit": {"amount": "75000.00", "currency": "USD"},
        "cardholderCount": 120,
        "activeCardCount": 110,
        "currentProducts": ["legacy_commercial_card"],
        "customer": {
            "customerId": "customer_demo",
            "fullName": "Jordan Lee",
            "role": "Controller",
        },
        "currentCards": [
            {
                "productId": "legacy_commercial_card",
                "productName": "Legacy Commercial Card",
                "cardLastFour": "4242",
                "cardTier": "standard",
                "paymentType": "pay_in_full",
                "openedOn": "2023-01-15",
                "summary": "Fictional legacy commercial card with flat one-point rewards.",
                "features": ["flat rewards on all purchases", "employee cards"],
                "spendCategories": ["procurement", "software"],
                "controls": ["transaction limit"],
                "integrations": ["accounting export"],
                "rewardType": "points",
                "rewardUnit": "points_per_usd",
                "baseRewardRate": "1.00",
                "rewardSummary": "Earn 1 fictional point per USD.",
                "rewardDetails": ["Earn 1 fictional point per USD on all eligible purchases."],
                "welcomeOfferSummary": "No introductory reward or APR offer.",
                "welcomeBonusPoints": 0,
                "welcomeBonusValueAmount": "0.00",
                "welcomeBonusSpendAmount": "0.00",
                "welcomeBonusSpendMonths": 0,
                "annualFeeAmount": {"amount": "95.00", "currency": "USD"},
                "additionalCardFeeAmount": "25.00",
                "foreignTransactionFeePercent": "3.00",
                "balanceTransferFeePercent": "0.00",
                "cashAdvanceFeePercent": "5.00",
                "latePaymentFeeAmount": "40.00",
                "returnedPaymentFeeAmount": "35.00",
                "minimumInterestChargeAmount": "0.00",
                "purchaseAprMinPercent": None,
                "purchaseAprMaxPercent": None,
                "introPurchaseAprPercent": None,
                "introPurchaseAprMonths": 0,
                "balanceTransferAprPercent": None,
                "introBalanceTransferAprPercent": None,
                "introBalanceTransferMonths": 0,
                "cashAdvanceAprPercent": None,
                "penaltyAprPercent": None,
                "gracePeriodDays": 25,
                "feeTerms": ["The annual program fee is 95.00 USD."],
                "travelBenefits": [],
                "protectionBenefits": [],
                "creditLimitTerms": "Fictional legacy card limits are assigned per employee.",
                "termsSummary": "All balances are due in full each cycle; no APR applies.",
                "tradeoffs": ["No purchase-order matching or vendor allowlists."],
                "disclosures": ["Fictional legacy product for demonstration only."],
            }
        ],
        "recentTransactions": [
            {
                "transactionId": "txn_demo_001",
                "postedAt": "2026-06-28T12:00:00Z",
                "merchantName": "Fabrikam Office Supply",
                "amount": {"amount": "250.00", "currency": "USD"},
                "category": "procurement",
                "transactionType": "purchase",
                "cardLastFour": "4242",
                "merchantCity": "Seattle",
                "merchantCountry": "United States",
                "status": "posted",
            }
        ],
        "feeAssessments": [
            {
                "feeId": "fee_demo_annual",
                "feeType": "annual_program",
                "assessedAt": "2026-06-01T08:00:00Z",
                "amount": {"amount": "95.00", "currency": "USD"},
                "cardLastFour": "4242",
                "explanation": "The annual program fee posted on the account anniversary.",
                "status": "posted",
            }
        ],
        "trailingTwelveMonthSpend": {"amount": "750000.00", "currency": "USD"},
        "spendByCategory": {"procurement": "70.00", "software": "30.00"},
        "needProfile": {
            "travel": False,
            "vendorControls": True,
            "fleet": False,
            "virtualCards": True,
        },
        "requestedCardholderBand": "100_249",
        "requestedCapabilities": ["purchase order controls"],
        "currentCapabilityGaps": ["single use virtual cards"],
        "currentPainPoints": ["Manual vendor reconciliation"],
        "serviceNotes": ["Internal synthetic note"],
        "reviewDate": "2026-12-01",
        "asOf": "2026-07-01T00:00:00Z",
        "sourceVersion": "2.0.0",
    }


def product_payload() -> dict:
    return {
        "schemaVersion": 1,
        "productId": "foundry_purchasing_control",
        "name": "Foundry Purchasing Control",
        "fictional": True,
        "category": "purchasing",
        "cardTier": "specialty",
        "paymentType": "pay_in_full",
        "segment": "midmarket",
        "summary": "Fictional purchasing controls for distributed procurement teams.",
        "idealFor": ["distributed procurement"],
        "features": ["purchase order matching", "merchant controls"],
        "spendCategories": ["procurement", "software"],
        "controls": ["merchant category", "transaction limit"],
        "integrations": ["erp export"],
        "rewardType": "none",
        "rewardUnit": "none",
        "baseRewardRate": "0.00",
        "rewardDetails": ["This product does not earn rewards."],
        "welcomeOfferSummary": "No introductory reward or APR offer.",
        "welcomeBonusPoints": 0,
        "welcomeBonusValueAmount": "0.00",
        "welcomeBonusSpendAmount": "0.00",
        "welcomeBonusSpendMonths": 0,
        "annualFeeAmount": "95.00",
        "additionalCardFeeAmount": "0.00",
        "foreignTransactionFeePercent": "3.00",
        "balanceTransferFeePercent": "0.00",
        "cashAdvanceFeePercent": "0.00",
        "latePaymentFeeAmount": "39.00",
        "returnedPaymentFeeAmount": "35.00",
        "minimumInterestChargeAmount": "0.00",
        "purchaseAprMinPercent": None,
        "purchaseAprMaxPercent": None,
        "introPurchaseAprPercent": None,
        "introPurchaseAprMonths": 0,
        "balanceTransferAprPercent": None,
        "introBalanceTransferAprPercent": None,
        "introBalanceTransferMonths": 0,
        "cashAdvanceAprPercent": None,
        "penaltyAprPercent": None,
        "gracePeriodDays": 25,
        "feeDetails": ["The annual program fee is 95.00 USD."],
        "travelBenefits": [],
        "protectionBenefits": ["Purchase controls do not insure purchased goods."],
        "creditLimitTerms": "Limits are assigned after fictional review; no minimum is promised.",
        "feeScheduleComplete": True,
        "interestTermsComplete": True,
        "eligibleRevenueBands": ["25m_50m"],
        "termsSummary": "Fictional annual program fee with per-card pricing.",
        "tradeoffs": ["No points or cashback rewards."],
        "disclosures": ["Fictional product for demonstration only."],
        "active": True,
        "effectiveFrom": "2026-01-01T00:00:00Z",
        "effectiveTo": None,
        "catalogVersion": "1.0.0",
        "termsVersion": "1.0.0",
        "sourceUrn": "urn:midmarket-cards:catalog:foundry_purchasing_control:v1",
        "searchText": "Purchasing procurement controls purchase order matching.",
    }


def test_money_requires_exact_nonnegative_two_decimal_scale() -> None:
    assert Money.model_validate({"amount": "12.30", "currency": "USD"}).model_dump_json(
        by_alias=True
    ) == '{"amount":"12.30","currency":"USD"}'
    with pytest.raises(ValidationError):
        Money.model_validate({"amount": "12.345", "currency": "USD"})


def test_account_totals_and_spend_percentages_must_reconcile() -> None:
    assert CommercialCardAccountProfile.model_validate(account_payload()).account_id == "account_demo"

    invalid = account_payload()
    invalid["aggregateAvailableCredit"]["amount"] = "74000.00"
    with pytest.raises(ValidationError, match="reconcile"):
        CommercialCardAccountProfile.model_validate(invalid)

    invalid = account_payload()
    invalid["spendByCategory"]["software"] = "20.00"
    with pytest.raises(ValidationError, match="total 100"):
        CommercialCardAccountProfile.model_validate(invalid)

    invalid = account_payload()
    invalid["feeAssessments"][0]["relatedTransactionId"] = "txn_missing"
    with pytest.raises(ValidationError, match="unknown transaction"):
        CommercialCardAccountProfile.model_validate(invalid)


def test_ranking_projection_ignores_every_prohibited_account_field() -> None:
    baseline = CommercialCardAccountProfile.model_validate(account_payload())
    changed_payload = deepcopy(account_payload())
    changed_payload.update(
        {
            "companyName": "Different Synthetic Company",
            "industry": "Different synthetic industry",
            "headquartersRegion": "Different Test Region",
            "annualRevenueBand": "100m_250m",
            "relationshipStatus": "strategic",
            "delinquencyStatus": "past_due",
            "aggregateCreditLimit": {"amount": "200000.00", "currency": "USD"},
            "aggregateCurrentBalance": {"amount": "50000.00", "currency": "USD"},
            "aggregateAvailableCredit": {"amount": "150000.00", "currency": "USD"},
            "serviceNotes": ["A different private service note"],
        }
    )
    changed = CommercialCardAccountProfile.model_validate(changed_payload)

    assert to_ranking_signals(changed) == to_ranking_signals(baseline)


def test_product_contract_rejects_owner_contact_and_production_fields() -> None:
    product = CommercialCardProduct.model_validate(product_payload())
    assert product.fictional is True

    owner_field = product_payload()
    owner_field["accountId"] = "account_demo"
    with pytest.raises(ValidationError, match="accountId"):
        CommercialCardProduct.model_validate(owner_field)

    contact_text = product_payload()
    contact_text["summary"] = "Contact demo.user@example.com for production export details."
    with pytest.raises(ValidationError, match="prohibited"):
        CommercialCardProduct.model_validate(contact_text)


def test_unsupported_schema_major_is_rejected() -> None:
    invalid = product_payload()
    invalid["schemaVersion"] = 2
    with pytest.raises(ValidationError, match="Input should be 1"):
        CommercialCardProduct.model_validate(invalid)


def test_domain_timestamps_accept_utc_wire_values() -> None:
    account = CommercialCardAccountProfile.model_validate(account_payload())
    assert account.as_of == datetime(2026, 7, 1, tzinfo=UTC)


def test_curated_dataset_manifest_and_cross_record_contracts_pass() -> None:
    dataset = load_curated_dataset()

    assert dataset.manifest.dataset_version == "2.1.0"
    assert len(dataset.accounts) == 5
    assert len(dataset.products) == 20
    assert all(account.synthetic for account in dataset.accounts)
    assert all(len(account.recent_transactions) == 6 for account in dataset.accounts)
    assert all(account.fee_assessments for account in dataset.accounts)
    assert {fee.fee_type.value for account in dataset.accounts for fee in account.fee_assessments} >= {
        "additional_card",
        "annual_program",
        "cash_advance",
        "foreign_transaction",
        "late_payment",
        "returned_payment",
    }
    assert all(product.fictional for product in dataset.products)
    assert all(product.tradeoffs and product.disclosures for product in dataset.products)
    assert {product.card_tier for product in dataset.products} >= {
        "standard",
        "premium",
        "platinum",
    }
    assert {category for product in dataset.products for category in product.spend_categories} >= {
        "dining",
        "travel",
    }
    assert all(product.fee_schedule_complete for product in dataset.products)
    assert all(product.interest_terms_complete for product in dataset.products)
    assert all(product.additional_card_fee_amount >= 0 for product in dataset.products)
    assert all(product.foreign_transaction_fee_percent >= 0 for product in dataset.products)
    assert all(product.late_payment_fee_amount >= 0 for product in dataset.products)
    assert all(product.returned_payment_fee_amount >= 0 for product in dataset.products)
    assert all(product.grace_period_days >= 0 for product in dataset.products)
    assert all(
        product.purchase_apr_min_percent is not None
        and product.purchase_apr_max_percent is not None
        for product in dataset.products
        if product.payment_type != "pay_in_full"
    )


def _copy_curated_data(tmp_path: Path) -> Path:
    for file_name in ("accounts.json", "products.json", "manifest.json"):
        (tmp_path / file_name).write_bytes((DATA_ROOT / file_name).read_bytes())
    return tmp_path


def _update_manifest_hash(data_root: Path, file_name: str) -> None:
    manifest_path = data_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    content = (data_root / file_name).read_bytes().replace(b"\r\n", b"\n")
    manifest["files"][file_name]["sha256"] = hashlib.sha256(content).hexdigest()
    manifest_path.write_text(
        json.dumps(manifest, indent=2) + "\n",
        encoding="utf-8",
    )


def test_curated_dataset_rejects_hash_drift(tmp_path: Path) -> None:
    data_root = _copy_curated_data(tmp_path)
    (data_root / "products.json").write_text("[]\n", encoding="utf-8")

    with pytest.raises(ValueError, match="hash mismatch"):
        load_curated_dataset(data_root)


@pytest.mark.parametrize("line_ending", [b"\n", b"\r\n"])
def test_curated_dataset_hashes_are_line_ending_invariant(
    tmp_path: Path,
    line_ending: bytes,
) -> None:
    data_root = _copy_curated_data(tmp_path)
    for file_name in ("accounts.json", "products.json"):
        path = data_root / file_name
        content = path.read_bytes().replace(b"\r\n", b"\n")
        path.write_bytes(content.replace(b"\n", line_ending))

    dataset = load_curated_dataset(data_root)

    assert len(dataset.accounts) == 5
    assert len(dataset.products) == 20


def test_curated_product_source_rejects_owner_fields_before_model_parsing(
    tmp_path: Path,
) -> None:
    data_root = _copy_curated_data(tmp_path)
    product_path = data_root / "products.json"
    products = json.loads(product_path.read_text(encoding="utf-8"))
    products[0]["companyName"] = "Forbidden Synthetic Owner"
    product_path.write_text(json.dumps(products, indent=2) + "\n", encoding="utf-8")
    _update_manifest_hash(data_root, "products.json")

    with pytest.raises(ValueError, match="prohibited fields"):
        load_curated_dataset(data_root)


def test_curated_source_rejects_realistic_contacts_and_production_markers(
    tmp_path: Path,
) -> None:
    data_root = _copy_curated_data(tmp_path)
    account_path = data_root / "accounts.json"
    accounts = json.loads(account_path.read_text(encoding="utf-8"))
    accounts[0]["serviceNotes"] = ["Production export contact demo.user@example.com"]
    account_path.write_text(json.dumps(accounts, indent=2) + "\n", encoding="utf-8")
    _update_manifest_hash(data_root, "accounts.json")

    with pytest.raises(ValueError, match="production-export marker"):
        load_curated_dataset(data_root)


def test_cross_language_fixture_validates_every_wire_contract() -> None:
    fixture_path = (
        Path(__file__).parents[1]
        / "apps"
        / "artagent"
        / "usecases"
        / "midmarket_credit_cards"
        / "contracts"
        / "fixtures.json"
    )
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))

    assert CommercialCardAccountProfile.model_validate(fixture["account"])
    assert CommercialCardNeeds.model_validate(fixture["needs"])
    assert CommercialCardProduct.model_validate(fixture["product"])
    assert AccountRankingSignals.model_validate(fixture["rankingSignals"])
    assert RecommendationSet.model_validate(fixture["recommendation"])
    assert ConsentEvent.model_validate(fixture["consent"])
    assert ReferralRecord.model_validate(fixture["referral"])
    assert ProjectionContract.model_validate(fixture["projection"])
    projection_events = [
        ProjectionContract.model_validate(event) for event in fixture["projectionEvents"]
    ]
    assert [event.sequence for event in projection_events] == list(range(1, 12))
    assert projection_events[7].type == "TOOL_CALL_RESULT"