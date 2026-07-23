from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.api.sessions import (
    require_midmarket_cards_exposed,
    router,
    stream_projection_events,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.domain.models import (
    FeeType,
    Money,
    SessionFeeCredit,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.demo_catalog import (
    DemoCompany,
    DemoCompanyCatalog,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.session_resources import (
    RedisFeeCreditStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    ProjectionReplay,
    RedisProjectionStore,
    _normalize_turn_id,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.proxy_security import (
    ProxyAssertionAuthority,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    Principal,
    SessionAuthority,
    SessionBinding,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeBindingStore:
    def __init__(self) -> None:
        self.bindings: dict[str, SessionBinding] = {}

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        assert ttl_seconds > 0
        self.bindings[binding.session_id] = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        return self.bindings.get(session_id)

    async def delete(self, session_id: str) -> bool:
        return self.bindings.pop(session_id, None) is not None


class EmptyProjectionRedis:
    def __init__(self) -> None:
        self.deleted_keys: list[str] = []

    async def read_stream_bounds_async(self, stream_key: str):
        return None

    async def delete_session_async(self, session_id: str) -> int:
        self.deleted_keys.append(session_id)
        return 1


class EmptyFeeCreditRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    async def get_value_async(self, _key: str) -> str | None:
        return self.values.get(_key)

    async def set_value_if_absent_async(
        self,
        key: str,
        value: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        assert ttl_seconds > 0
        if key in self.values:
            return False
        self.values[key] = value
        return True

    async def delete_value_if_equals_async(self, key: str, expected_value: str) -> bool:
        if self.values.get(key) != expected_value:
            return False
        del self.values[key]
        return True


def create_test_app(
    *,
    authenticated: bool = True,
    authority_available: bool = True,
    exposed: bool = True,
) -> FastAPI:
    app = FastAPI()
    app.state.midmarket_cards_demo_catalog = DemoCompanyCatalog(
        (
            DemoCompany(
                account_id="account-a",
                company_id="company-a",
                company_name="Company A (Synthetic)",
                customer_name="Jordan Lee",
                customer_role="Controller",
                source_tenant_id="tenant-demo",
                source_subject_id="owner-demo",
            ),
        )
    )
    if exposed:
        app.dependency_overrides[require_midmarket_cards_exposed] = lambda: None
    proxy_authority = ProxyAssertionAuthority("phase-zero-test-signing-key-32-bytes-minimum")
    app.state.midmarket_cards_proxy_assertion_authority = proxy_authority
    if authority_available:
        app.state.midmarket_cards_session_authority = SessionAuthority(
            FakeBindingStore(),
            signing_key="phase-zero-test-signing-key-32-bytes-minimum",
            allowed_origins={"https://cards.example.test"},
        )
        app.state.midmarket_cards_projection_store = RedisProjectionStore(EmptyProjectionRedis())
        app.state.midmarket_cards_fee_credit_store = RedisFeeCreditStore(EmptyFeeCreditRedis())

    if authenticated:
        assertion = proxy_authority.issue(Principal(tenant_id="tenant-a", subject="user-a"))

        @app.middleware("http")
        async def set_test_proxy_assertion(request, call_next):
            request.scope["headers"].append(
                (
                    ProxyAssertionAuthority.HEADER_NAME.encode("ascii"),
                    assertion.encode("ascii"),
                )
            )
            return await call_next(request)

    app.include_router(router, prefix="/api/v1/usecases/midmarket-credit-cards")
    return app


def test_normalize_turn_id_coerces_provider_ids_to_browser_identifier_grammar() -> None:
    # Mixed-case VoiceLive call ids must be lowercased so the browser schema
    # (^[a-z0-9][a-z0-9_-]{2,127}$) accepts them and the SSE stream survives.
    assert _normalize_turn_id("call_Jq8K2xZ") == "call_jq8k2xz"
    # Disallowed characters are replaced; a valid leading char is preserved.
    assert _normalize_turn_id("turn:ABC.123") == "turn-abc-123"
    # Empty / unusable values collapse to None (a schema-valid nullable turnId).
    assert _normalize_turn_id(None) is None
    assert _normalize_turn_id("") is None
    assert _normalize_turn_id("!!") is None


def test_session_endpoint_mints_owner_bound_capabilities() -> None:
    with TestClient(create_test_app()) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        )

    assert response.status_code == 201
    payload = response.json()
    assert payload["sessionId"]
    assert payload["accountId"] == "account-a"
    assert payload["scenario"] == "midmarket_credit_cards"
    assert payload["orchestrationMode"] == "voice_live"
    assert payload["voiceWebsocketUrl"].startswith("/api/v1/browser/conversation?")
    assert payload["agUiAgentId"] == "midmarket-cards"
    assert payload["capabilities"]["voice"] != payload["capabilities"]["projection"]


def test_owner_can_refresh_capabilities_without_creating_another_session() -> None:
    app = create_test_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        ).json()
        refreshed = client.post(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{created['sessionId']}/capabilities",
        )

    assert refreshed.status_code == 200
    payload = refreshed.json()
    assert payload["sessionId"] == created["sessionId"]
    assert payload["capabilities"]["voice"] != created["capabilities"]["voice"]
    assert payload["capabilities"]["projection"] != created["capabilities"]["projection"]


def test_owner_can_pre_warm_voice_live_session(monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.artagent.backend.voice.voicelive import handler as voicelive_handler

    prepare = AsyncMock(return_value=True)
    monkeypatch.setattr(voicelive_handler, "prepare_voicelive_session_warmup", prepare)
    app = create_test_app()
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        ).json()
        warmed = client.post(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{created['sessionId']}/voice-live/warmup"
        )

    assert warmed.status_code == 200
    assert warmed.json() == {"sessionId": created["sessionId"], "ready": True}
    prepare.assert_awaited_once_with(
        app.state,
        session_id=created["sessionId"],
        scenario_name="midmarket_credit_cards",
    )


def test_owner_can_reset_session_and_remove_retained_projection() -> None:
    app = create_test_app()
    projection_redis = app.state.midmarket_cards_projection_store._redis
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "speech_cascade"},
        ).json()
        asyncio.run(
            app.state.midmarket_cards_fee_credit_store.create(
                SessionFeeCredit(
                    tenant_id="tenant-a",
                    subject_id="user-a",
                    session_id=created["sessionId"],
                    account_id="account-a",
                    fee_id="fee-demo",
                    fee_type=FeeType.FOREIGN_TRANSACTION,
                    amount=Money(amount="85.20"),
                    credited_at=datetime.now(UTC),
                )
            )
        )
        reset = client.delete(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{created['sessionId']}"
        )
        refresh = client.post(
            f"/api/v1/usecases/midmarket-credit-cards/sessions/{created['sessionId']}/capabilities"
        )

    assert reset.status_code == 200
    assert reset.json() == {"sessionId": created["sessionId"], "reset": True}
    assert refresh.status_code == 404
    assert projection_redis.deleted_keys == [
        f"midmarket-cards:projection:{{{created['sessionId']}}}:events",
        f"midmarket-cards:projection:{{{created['sessionId']}}}:sequence",
    ]
    assert app.state.midmarket_cards_fee_credit_store._redis.values == {}


def test_session_endpoint_rejects_missing_identity() -> None:
    with TestClient(create_test_app(authenticated=False)) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        )

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"
    assert response.json()["correlationId"]


def test_session_endpoint_rejects_raw_easyauth_header() -> None:
    with TestClient(create_test_app(authenticated=False)) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            headers={"X-MS-CLIENT-PRINCIPAL": "browser-spoofable"},
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        )

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"


def test_hidden_use_case_keeps_route_mounted_but_blocks_new_sessions() -> None:
    with TestClient(create_test_app(exposed=False)) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "voice_live"},
        )

    assert response.status_code == 404
    assert response.json()["code"] == "resource_not_found"


def test_session_endpoint_returns_stable_dependency_error() -> None:
    with TestClient(create_test_app(authority_available=False)) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-a", "orchestrationMode": "speech_cascade"},
        )

    assert response.status_code == 503
    assert response.json()["code"] == "dependency_unavailable"
    assert response.json()["message"] == "Session service is unavailable"
    assert response.json()["fieldErrors"] == []


def test_session_endpoint_rejects_unknown_fields_and_modes() -> None:
    with TestClient(create_test_app()) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={
                "accountId": "account-a",
                "orchestrationMode": "caller_controlled",
                "scenario": "banking",
            },
        )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"


def test_session_endpoint_rejects_unknown_demo_selector_before_minting() -> None:
    app = create_test_app()
    store = app.state.midmarket_cards_session_authority._store
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/sessions",
            json={"accountId": "account-unknown", "orchestrationMode": "voice_live"},
        )

    assert response.status_code == 404
    assert response.json()["code"] == "resource_not_found"
    assert store.bindings == {}


def test_projection_attach_authorizes_before_streaming() -> None:
    app = create_test_app()
    authority = app.state.midmarket_cards_session_authority

    async def create_session():
        from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
            OrchestrationMode,
            Principal,
        )

        return await authority.create_session(
            Principal(tenant_id="tenant-a", subject="user-a"),
            account_id="account-a",
            orchestration_mode=OrchestrationMode.VOICE_LIVE,
        )

    import asyncio

    created = asyncio.run(create_session())
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/usecases/midmarket-credit-cards/ag-ui/attach",
            headers={"Origin": "https://attacker.example.test"},
            json={"capability": created.projection_capability},
        )

    assert response.status_code == 404
    assert response.json()["code"] == "resource_not_found"


@pytest.mark.asyncio
async def test_empty_projection_emits_one_heartbeat_after_block_interval() -> None:
    class ConnectedRequest:
        async def is_disconnected(self) -> bool:
            return False

    class EmptyProjectionStore:
        def __init__(self) -> None:
            self.block_intervals: list[int] = []

        async def replay(self, binding, *, cursor, limit, block_ms):
            self.block_intervals.append(block_ms)
            return ProjectionReplay(events=(), cursor="0-0", gap=False)

    store = EmptyProjectionStore()
    binding = SessionBinding(
        session_id="session-a",
        tenant_id="tenant-a",
        subject="user-a",
        account_id="account-a",
        scenario="midmarket_credit_cards",
        orchestration_mode="voice_live",
        created_at=1,
        expires_at=3601,
    )
    stream = stream_projection_events(
        ConnectedRequest(),
        store=store,
        binding=binding,
        cursor=None,
        heartbeat_seconds=0.025,
    )

    assert await anext(stream) == ": heartbeat\n\n"
    assert store.block_intervals == [25]
    await stream.aclose()


@pytest.mark.asyncio
async def test_empty_projection_default_heartbeat_precedes_redis_socket_timeout() -> None:
    class ConnectedRequest:
        async def is_disconnected(self) -> bool:
            return False

    class EmptyProjectionStore:
        def __init__(self) -> None:
            self.block_intervals: list[int] = []

        async def replay(self, binding, *, cursor, limit, block_ms):
            self.block_intervals.append(block_ms)
            return ProjectionReplay(events=(), cursor="0-0", gap=False)

    store = EmptyProjectionStore()
    binding = SessionBinding(
        session_id="session-a",
        tenant_id="tenant-a",
        subject="user-a",
        account_id="account-a",
        scenario="midmarket_credit_cards",
        orchestration_mode="voice_live",
        created_at=1,
        expires_at=3601,
    )
    stream = stream_projection_events(
        ConnectedRequest(),
        store=store,
        binding=binding,
        cursor=None,
    )

    assert await anext(stream) == ": heartbeat\n\n"
    assert store.block_intervals == [500]
    await stream.aclose()
