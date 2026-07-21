from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from apps.artagent.usecases.midmarket_credit_cards.backend.api import router
from apps.artagent.usecases.midmarket_credit_cards.backend.api.sessions import (
    require_midmarket_cards_exposed,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.application.referrals import (
    StoredReferral,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    ConsentEvent,
    RecommendationSet,
    ReferralRecord,
    SessionFeeCredit,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.demo_catalog import (
    DemoCompanyCatalog,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import RedisProjectionStore
from apps.artagent.usecases.midmarket_credit_cards.backend.proxy_security import (
    ProxyAssertionAuthority,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.resources import (
    MidmarketCardsDataResources,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    Principal,
    SessionAuthority,
    SessionBinding,
)
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient


class FakeBindingStore:
    def __init__(self) -> None:
        self.bindings: dict[str, SessionBinding] = {}

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        assert ttl_seconds > 0
        self.bindings[binding.session_id] = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        return self.bindings.get(session_id)


class EmptyProjectionRedis:
    async def read_stream_bounds_async(self, stream_key: str):
        return None

    async def read_events_blocking_async(self, stream_key: str, **kwargs):
        return None


class FakeAccounts:
    def __init__(self, account) -> None:
        self.account = account
        self.calls: list[dict] = []

    async def get_owned_account(self, **kwargs):
        self.calls.append(kwargs)
        return self.account


class FakeFeeCredits:
    def __init__(self) -> None:
        self.credit = None

    async def get_owned(self, **_kwargs):
        return self.credit


class FakeProducts:
    def __init__(self, product) -> None:
        self.product = product
        self.calls: list[str] = []

    async def get_product(self, product_id: str, *, as_of: datetime):
        assert as_of.tzinfo is not None
        self.calls.append(product_id)
        return self.product


class FakeRecommendations:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str, str, str], RecommendationSet] = {}
        self.calls: list[dict] = []

    async def save(self, recommendation: RecommendationSet) -> None:
        self.values[
            (
                recommendation.tenant_id,
                recommendation.subject_id,
                recommendation.session_id,
                recommendation.recommendation_id,
            )
        ] = recommendation

    async def get_owned(self, **kwargs):
        self.calls.append(kwargs)
        return self.values.get(
            (
                kwargs["tenant_id"],
                kwargs["subject_id"],
                kwargs["session_id"],
                kwargs["recommendation_id"],
            )
        )


class FakeConsents:
    def __init__(self) -> None:
        self.values: dict[str, ConsentEvent] = {}

    async def create(self, consent: ConsentEvent, *, now: datetime) -> None:
        assert consent.expires_at > now
        self.values[consent.consent_event_id] = consent

    async def consume(self, **kwargs):
        consent = self.values.pop(kwargs["consent_event_id"], None)
        if consent is None:
            return None
        expected = (
            consent.tenant_id == kwargs["tenant_id"]
            and consent.subject_id == kwargs["subject_id"]
            and consent.session_id == kwargs["session_id"]
            and consent.account_id == kwargs["account_id"]
            and consent.recommendation_id == kwargs["recommendation_id"]
            and tuple(sorted(consent.product_ids)) == kwargs["product_ids"]
            and tuple(sorted(consent.disclosure_versions)) == kwargs["disclosure_versions"]
        )
        return consent if expected else None


class FakeReferrals:
    def __init__(self) -> None:
        self.values: dict[tuple[str, str, str], StoredReferral] = {}
        self.get_calls: list[dict] = []

    async def find_by_idempotency_key(self, **kwargs):
        return self.values.get(
            (kwargs["tenant_id"], kwargs["subject_id"], kwargs["idempotency_key"])
        )

    async def insert(
        self,
        *,
        record: ReferralRecord,
        idempotency_key: str,
        payload_fingerprint: str,
    ) -> None:
        self.values[(record.tenant_id, record.subject_id, idempotency_key)] = StoredReferral(
            record=record,
            payload_fingerprint=payload_fingerprint,
        )

    async def get_owned(self, **kwargs):
        self.get_calls.append(kwargs)
        for stored in self.values.values():
            record = stored.record
            if (
                record.referral_id == kwargs["referral_id"]
                and record.tenant_id == kwargs["tenant_id"]
                and record.subject_id == kwargs["subject_id"]
                and record.session_id == kwargs["session_id"]
            ):
                return record
        return None


def _recommendation(binding: SessionBinding, product) -> RecommendationSet:
    return RecommendationSet(
        recommendation_id="recommendation_api_demo",
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
        account_id=binding.account_id,
        catalog_version=product.catalog_version,
        query_fingerprint="a" * 64,
        created_at=datetime.now(UTC),
        status="complete",
        items=[
            {
                "productId": product.product_id,
                "productName": product.name,
                "productSummary": product.summary,
                "totalScore": 0.9,
                "scoreBreakdown": {
                    "retrieval": 0.9,
                    "preferenceFit": 0.9,
                    "capabilityCoverage": 0.9,
                    "costFit": 0.9,
                    "operationalFit": 0.9,
                },
                "reasons": ["Matches the stated controls.", "Fits the synthetic profile."],
                "tradeoff": product.tradeoffs[0],
                "confidence": "high",
                "termsVersion": product.terms_version,
                "termsAsOf": product.effective_from.date(),
            }
        ],
    )


def create_test_app():
    dataset = load_curated_dataset()
    account = dataset.accounts[0]
    authority = SessionAuthority(
        FakeBindingStore(),
        signing_key="resource-api-test-signing-key-32-bytes-minimum",
        allowed_origins={"https://cards.example.test"},
    )
    created = asyncio.run(
        authority.create_session(
            Principal(tenant_id="tenant-a", subject="user-a"),
            account_id=account.account_id,
            orchestration_mode=OrchestrationMode.VOICE_LIVE,
        )
    )
    accounts = FakeAccounts(account)
    products = FakeProducts(dataset.products[0])
    recommendations = FakeRecommendations()
    asyncio.run(recommendations.save(_recommendation(created.binding, dataset.products[0])))
    resources = MidmarketCardsDataResources(
        catalog=DemoCompanyCatalog.from_dataset(dataset),
        accounts=accounts,
        fee_credits=FakeFeeCredits(),
        products=products,
        recommendations=recommendations,
        consents=FakeConsents(),
        referrals=FakeReferrals(),
    )

    app = FastAPI()
    app.dependency_overrides[require_midmarket_cards_exposed] = lambda: None
    app.state.midmarket_cards_session_authority = authority
    proxy_authority = ProxyAssertionAuthority("resource-api-test-signing-key-32-bytes-minimum")
    app.state.midmarket_cards_proxy_assertion_authority = proxy_authority
    app.state.midmarket_cards_projection_store = RedisProjectionStore(EmptyProjectionRedis())
    app.state.midmarket_cards_demo_catalog = DemoCompanyCatalog.from_dataset(dataset)
    app.state.midmarket_cards_data_resources = resources

    @app.middleware("http")
    async def set_test_claims(request: Request, call_next):
        assertion = proxy_authority.issue(
            Principal(
                tenant_id="tenant-a",
                subject=request.headers.get("x-test-subject", "user-a"),
            )
        )
        request.scope["headers"].append(
            (
                ProxyAssertionAuthority.HEADER_NAME.encode("ascii"),
                assertion.encode("ascii"),
            )
        )
        return await call_next(request)

    app.include_router(router, prefix="/api/v1/usecases/midmarket-credit-cards")
    return app, created.binding, resources


def test_demo_selector_and_account_summary_do_not_expose_source_owners() -> None:
    app, binding, resources = create_test_app()
    with TestClient(app) as client:
        companies = client.get("/api/v1/usecases/midmarket-credit-cards/demo-companies")
        summary = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{binding.session_id}/account-summary"
        )
        product = client.get(
            "/api/v1/usecases/midmarket-credit-cards/products/product_demo",
            params={"sessionId": binding.session_id},
        )

    assert companies.status_code == 200
    assert set(companies.json()[0]) == {
        "accountId",
        "companyId",
        "companyName",
        "customerName",
        "customerRole",
        "synthetic",
    }
    assert summary.status_code == 200
    assert "tenantId" not in summary.json() and "subjectId" not in summary.json()
    assert "serviceNotes" not in summary.json()
    assert isinstance(summary.json()["aggregateCreditLimit"]["amount"], str)
    assert all(isinstance(value, str) for value in summary.json()["spendByCategory"].values())
    assert summary.json()["customer"]["fullName"] == resources.accounts.account.customer.full_name
    assert len(summary.json()["recentTransactions"]) == 6
    assert summary.json()["feeAssessments"]
    assert product.status_code == 200
    assert "sourceUrn" not in product.json() and "searchText" not in product.json()
    assert "foreignTransactionFeePercent" in product.json()
    assert "rewardDetails" in product.json()
    assert resources.accounts.calls == [
        {
            "tenant_id": "tenant_demo",
            "subject_id": resources.accounts.account.subject_id,
            "account_id": binding.account_id,
        }
    ]


def test_account_summary_applies_session_fee_credit_and_reconciles_balances() -> None:
    app, binding, resources = create_test_app()
    account = resources.accounts.account
    fee = account.fee_assessments[0]
    resources.fee_credits.credit = SessionFeeCredit(
        tenant_id=binding.tenant_id,
        subject_id=binding.subject,
        session_id=binding.session_id,
        account_id=binding.account_id,
        fee_id=fee.fee_id,
        fee_type=fee.fee_type,
        amount=fee.amount,
        credited_at=datetime.now(UTC),
    )

    with TestClient(app) as client:
        summary = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{binding.session_id}/account-summary"
        )

    payload = summary.json()
    assert summary.status_code == 200
    assert payload["feeAssessments"][0]["status"] == "credited"
    assert payload["aggregateCurrentBalance"]["amount"] == format(
        account.aggregate_current_balance.amount - fee.amount.amount,
        ".2f",
    )
    assert payload["aggregateAvailableCredit"]["amount"] == format(
        account.aggregate_available_credit.amount + fee.amount.amount,
        ".2f",
    )


def test_foreign_session_is_rejected_before_account_and_product_reads() -> None:
    app, binding, resources = create_test_app()
    with TestClient(app) as client:
        account = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{binding.session_id}/account-summary",
            headers={"X-Test-Subject": "user-b"},
        )
        product = client.get(
            "/api/v1/usecases/midmarket-credit-cards/products/product_demo",
            params={"sessionId": binding.session_id},
            headers={"X-Test-Subject": "user-b"},
        )

    assert account.status_code == 404 and product.status_code == 404
    assert account.json()["code"] == product.json()["code"] == "resource_not_found"
    assert resources.accounts.calls == []
    assert resources.products.calls == []


def test_consent_and_referral_are_exact_idempotent_and_one_use() -> None:
    app, binding, resources = create_test_app()
    recommendation = next(iter(resources.recommendations.values.values()))
    product_id = recommendation.items[0].product_id
    with TestClient(app) as client:
        recommendation_response = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/recommendations/{recommendation.recommendation_id}",
            params={"sessionId": binding.session_id},
        )
        consent = client.post(
            "/api/v1/usecases/midmarket-credit-cards/consent-events",
            json={
                "sessionId": binding.session_id,
                "recommendationId": recommendation.recommendation_id,
                "productIds": [product_id],
                "channel": "ui",
                "confirmed": True,
            },
        )
        request = {
            "sessionId": binding.session_id,
            "recommendationId": recommendation.recommendation_id,
            "selectedProductIds": [product_id],
            "customerGoals": ["controls"],
            "consentEventId": consent.json()["consentEventId"],
            "disclosureVersions": ["poc-disclosure-1.0.0"],
            "preferredFollowUpChannel": "secure_message",
        }
        missing_key = client.post(
            "/api/v1/usecases/midmarket-credit-cards/referrals",
            json=request,
        )
        created = client.post(
            "/api/v1/usecases/midmarket-credit-cards/referrals",
            json=request,
            headers={"Idempotency-Key": "referral-request-a"},
        )
        retried = client.post(
            "/api/v1/usecases/midmarket-credit-cards/referrals",
            json=request,
            headers={"Idempotency-Key": "referral-request-a"},
        )
        replayed = client.post(
            "/api/v1/usecases/midmarket-credit-cards/referrals",
            json=request,
            headers={"Idempotency-Key": "referral-request-b"},
        )
        receipt = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/referrals/{created.json()['referralId']}",
            params={"sessionId": binding.session_id},
        )
        foreign_receipt = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/referrals/{created.json()['referralId']}",
            params={"sessionId": binding.session_id},
            headers={"X-Test-Subject": "user-b"},
        )

    assert recommendation_response.status_code == 200
    assert "tenantId" not in recommendation_response.json()
    assert consent.status_code == 201
    assert consent.json()["actor"] == "customer"
    assert missing_key.status_code == 422
    assert created.status_code == 201
    assert retried.status_code == 201
    assert retried.json()["referralId"] == created.json()["referralId"]
    assert replayed.status_code == 409
    assert replayed.json()["code"] == "session_state_conflict"
    assert receipt.status_code == 200
    assert receipt.json()["referralId"] == created.json()["referralId"]
    assert "consentText" not in receipt.json()
    assert foreign_receipt.status_code == 404
    assert len(resources.referrals.get_calls) == 1


def test_openapi_declares_all_resource_routes_and_typed_error_correlation() -> None:
    app, binding, _resources = create_test_app()
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()
        response = client.get(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{binding.session_id}",
            headers={"X-Correlation-ID": "request-demo-123"},
        )

    expected = {
        "/api/v1/usecases/midmarket-credit-cards/demo-companies",
        "/api/v1/usecases/midmarket-credit-cards/sessions/{session_id}",
        "/api/v1/usecases/midmarket-credit-cards/sessions/{session_id}/account-summary",
        "/api/v1/usecases/midmarket-credit-cards/products/{product_id}",
        "/api/v1/usecases/midmarket-credit-cards/recommendations/{recommendation_id}",
        "/api/v1/usecases/midmarket-credit-cards/consent-events",
        "/api/v1/usecases/midmarket-credit-cards/referrals",
        "/api/v1/usecases/midmarket-credit-cards/referrals/{referral_id}",
    }
    assert expected <= set(schema["paths"])
    session_operation = schema["paths"][
        "/api/v1/usecases/midmarket-credit-cards/sessions/{session_id}"
    ]["get"]
    assert session_operation["responses"]["404"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/ErrorResponse")
    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "request-demo-123"
