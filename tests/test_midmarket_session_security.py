from __future__ import annotations

from dataclasses import replace

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    Principal,
    SessionAuthority,
    SessionAuthorizationError,
    SessionBinding,
    SessionChannel,
    principal_from_claims,
    principal_from_easyauth_identity,
)


class FakeBindingStore:
    def __init__(self) -> None:
        self.bindings: dict[str, SessionBinding] = {}
        self.read_count = 0
        self.write_count = 0

    async def set(self, binding: SessionBinding, *, ttl_seconds: int) -> None:
        assert ttl_seconds > 0
        self.write_count += 1
        self.bindings[binding.session_id] = binding

    async def get(self, session_id: str) -> SessionBinding | None:
        self.read_count += 1
        return self.bindings.get(session_id)

    async def delete(self, session_id: str) -> bool:
        return self.bindings.pop(session_id, None) is not None


@pytest.fixture
def store() -> FakeBindingStore:
    return FakeBindingStore()


@pytest.fixture
def authority(store: FakeBindingStore) -> SessionAuthority:
    return SessionAuthority(
        store,
        signing_key="phase-zero-test-signing-key-32-bytes-minimum",
        allowed_origins={"https://cards.example.test"},
        session_ttl_seconds=3600,
        capability_ttl_seconds=300,
    )


@pytest.mark.asyncio
async def test_session_is_server_minted_and_capabilities_are_channel_bound(
    authority: SessionAuthority,
    store: FakeBindingStore,
) -> None:
    principal = Principal(tenant_id="tenant-a", subject="user-a")

    created = await authority.create_session(
        principal,
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
        now=1_000,
    )
    authorized = await authority.authorize(
        created.voice_capability,
        channel=SessionChannel.VOICE,
        origin="https://cards.example.test",
        principal=principal,
        now=1_001,
    )

    assert created.binding.session_id != "account-a"
    assert authorized == created.binding
    assert authorized.scenario == "midmarket_credit_cards"
    assert authorized.orchestration_mode == "voice_live"
    assert created.voice_capability != created.projection_capability
    assert store.write_count == 1
    assert store.read_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["tamper", "channel", "origin", "expired"])
async def test_invalid_capability_fails_before_session_store_read(
    authority: SessionAuthority,
    store: FakeBindingStore,
    failure: str,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE,
        now=1_000,
    )
    capability = created.voice_capability
    channel = SessionChannel.VOICE
    origin = "https://cards.example.test"
    checked_at = 1_001

    if failure == "tamper":
        capability = f"{capability[:-1]}x"
    elif failure == "channel":
        channel = SessionChannel.PROJECTION
    elif failure == "origin":
        origin = "https://attacker.example.test"
    else:
        checked_at = 1_301

    with pytest.raises(SessionAuthorizationError):
        await authority.authorize(
            capability,
            channel=channel,
            origin=origin,
            now=checked_at,
        )

    assert store.read_count == 0


@pytest.mark.asyncio
async def test_cross_principal_and_modified_binding_are_rejected(
    authority: SessionAuthority,
    store: FakeBindingStore,
) -> None:
    owner = Principal(tenant_id="tenant-a", subject="user-a")
    created = await authority.create_session(
        owner,
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
        now=1_000,
    )

    with pytest.raises(SessionAuthorizationError):
        await authority.authorize(
            created.projection_capability,
            channel=SessionChannel.PROJECTION,
            origin="https://cards.example.test",
            principal=Principal(tenant_id="tenant-a", subject="user-b"),
            now=1_001,
        )

    store.bindings[created.binding.session_id] = replace(
        created.binding,
        account_id="account-b",
    )
    with pytest.raises(SessionAuthorizationError):
        await authority.authorize(
            created.voice_capability,
            channel=SessionChannel.VOICE,
            origin="https://cards.example.test",
            now=1_001,
        )


@pytest.mark.asyncio
async def test_rest_session_authorization_is_owner_bound_and_expiry_checked(
    authority: SessionAuthority,
) -> None:
    owner = Principal(tenant_id="tenant-a", subject="user-a")
    created = await authority.create_session(
        owner,
        account_id="account-a",
        orchestration_mode=OrchestrationMode.VOICE_LIVE,
        now=1_000,
    )

    assert (
        await authority.authorize_session(
            created.binding.session_id,
            principal=owner,
            now=1_001,
        )
        == created.binding
    )
    with pytest.raises(SessionAuthorizationError):
        await authority.authorize_session(
            created.binding.session_id,
            principal=Principal(tenant_id="tenant-a", subject="user-b"),
            now=1_001,
        )
    with pytest.raises(SessionAuthorizationError):
        await authority.authorize_session(
            created.binding.session_id,
            principal=owner,
            now=created.binding.expires_at,
        )


@pytest.mark.asyncio
async def test_owner_can_end_session_and_cross_principal_cannot(
    authority: SessionAuthority,
    store: FakeBindingStore,
) -> None:
    owner = Principal(tenant_id="tenant-a", subject="user-a")
    created = await authority.create_session(
        owner,
        account_id="account-a",
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE,
    )

    with pytest.raises(SessionAuthorizationError):
        await authority.end_session(
            created.binding.session_id,
            principal=Principal(tenant_id="tenant-a", subject="user-b"),
        )
    assert created.binding.session_id in store.bindings

    assert await authority.end_session(created.binding.session_id, principal=owner) == (
        created.binding
    )
    assert created.binding.session_id not in store.bindings
    with pytest.raises(SessionAuthorizationError):
        await authority.authorize_session(created.binding.session_id, principal=owner)


@pytest.mark.asyncio
async def test_internal_session_resolution_checks_namespace_and_expiry(
    authority: SessionAuthority,
    store: FakeBindingStore,
) -> None:
    created = await authority.create_session(
        Principal(tenant_id="tenant-a", subject="user-a"),
        account_id="account-a",
        orchestration_mode=OrchestrationMode.SPEECH_CASCADE,
        now=1_000,
    )

    assert (
        await authority.resolve_internal_session(
            created.binding.session_id,
            now=1_001,
        )
        == created.binding
    )
    with pytest.raises(SessionAuthorizationError):
        await authority.resolve_internal_session(
            created.binding.session_id,
            now=created.binding.expires_at,
        )

    store.bindings[created.binding.session_id] = replace(
        created.binding,
        scenario="other-scenario",
    )
    with pytest.raises(SessionAuthorizationError):
        await authority.resolve_internal_session(
            created.binding.session_id,
            now=1_001,
        )


def test_principal_is_derived_only_from_validated_owner_claims() -> None:
    assert principal_from_claims({"tid": "tenant-a", "oid": "user-a"}) == Principal(
        tenant_id="tenant-a",
        subject="user-a",
    )
    assert principal_from_claims({"tid": "tenant-a", "sub": "subject-a"}) == Principal(
        tenant_id="tenant-a",
        subject="subject-a",
    )

    for claims in ({}, {"tid": "tenant-a"}, {"oid": "user-a"}, {"tid": "", "oid": "user-a"}):
        with pytest.raises(SessionAuthorizationError):
            principal_from_claims(claims)


def test_principal_is_derived_from_easyauth_claims() -> None:
    identity = {
        "claims": [
            {
                "typ": "http://schemas.microsoft.com/identity/claims/tenantid",
                "val": "tenant-a",
            },
            {
                "typ": "http://schemas.microsoft.com/identity/claims/objectidentifier",
                "val": "user-a",
            },
        ]
    }

    assert principal_from_easyauth_identity(identity) == Principal(
        tenant_id="tenant-a",
        subject="user-a",
    )


@pytest.mark.asyncio
async def test_incomplete_binding_is_rejected_before_store_write(
    authority: SessionAuthority,
    store: FakeBindingStore,
) -> None:
    with pytest.raises(SessionAuthorizationError):
        await authority.create_session(
            Principal(tenant_id="tenant-a", subject=""),
            account_id="account-a",
            orchestration_mode=OrchestrationMode.VOICE_LIVE,
        )
    with pytest.raises(ValueError):
        await authority.create_session(
            Principal(tenant_id="tenant-a", subject="user-a"),
            account_id=" ",
            orchestration_mode=OrchestrationMode.VOICE_LIVE,
        )

    assert store.write_count == 0
