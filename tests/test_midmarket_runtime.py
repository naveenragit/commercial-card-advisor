import sys
from types import ModuleType, SimpleNamespace

import pytest
from apps.artagent.usecases.midmarket_credit_cards.backend import runtime as runtime_module
from apps.artagent.usecases.midmarket_credit_cards.backend.runtime import (
    MidmarketCardsLiveResources,
    MongoRuntimeScope,
    close_data_resources,
    create_live_data_resources,
    initialize_data_resources,
    initialize_session_authority,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.specification import (
    ACCOUNT_COLLECTION_NAME,
    REFERRAL_COLLECTION_NAME,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import SessionAuthority


class FakeRedisManager:
    def set_value(self, key: str, value: str, ttl_seconds: int) -> bool:
        return bool(key and value and ttl_seconds)

    def get_value(self, key: str) -> None:
        return None


class Closeable:
    def __init__(self, *, asynchronous: bool = True) -> None:
        self.asynchronous = asynchronous
        self.closed = False

    async def close(self) -> None:
        assert self.asynchronous
        self.closed = True


class SyncCloseable:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class RecordingMongoClient:
    def __init__(self) -> None:
        self.database_reads: list[str] = []
        self.collection_reads: list[tuple[str, str]] = []

    def __getitem__(self, database_name: str):
        self.database_reads.append(database_name)
        client = self

        class Database:
            def __getitem__(self, collection_name: str):
                client.collection_reads.append((database_name, collection_name))
                return (database_name, collection_name)

        return Database()


def test_mongo_runtime_scope_allows_only_configured_database_and_collections() -> None:
    client = RecordingMongoClient()
    scope = MongoRuntimeScope("application_database")

    assert scope.collection(
        client,
        database_name="application_database",
        collection_name=ACCOUNT_COLLECTION_NAME,
    ) == ("application_database", ACCOUNT_COLLECTION_NAME)
    assert scope.collection(
        client,
        database_name="application_database",
        collection_name=REFERRAL_COLLECTION_NAME,
    ) == ("application_database", REFERRAL_COLLECTION_NAME)
    assert client.database_reads == ["application_database", "application_database"]


@pytest.mark.parametrize(
    ("database_name", "collection_name"),
    [
        ("admin", ACCOUNT_COLLECTION_NAME),
        ("application_database", "users"),
        ("application_database", "system.profile"),
    ],
)
def test_mongo_runtime_scope_rejects_foreign_access_before_driver_read(
    database_name: str,
    collection_name: str,
) -> None:
    client = RecordingMongoClient()
    scope = MongoRuntimeScope("application_database")

    with pytest.raises(ValueError, match="outside the runtime allowlist"):
        scope.collection(
            client,
            database_name=database_name,
            collection_name=collection_name,
        )

    assert client.database_reads == []
    assert client.collection_reads == []


def test_live_resources_enable_timezone_aware_mongo_decoding(monkeypatch) -> None:
    class ConfiguredMongoClient(RecordingMongoClient):
        def __init__(self, uri: str, **kwargs) -> None:
            super().__init__()
            self.uri = uri
            self.kwargs = kwargs

    mongo_client = ConfiguredMongoClient("placeholder")
    monkeypatch.setattr(
        runtime_module,
        "AsyncMongoClient",
        lambda uri, **kwargs: (
            setattr(mongo_client, "uri", uri)
            or setattr(mongo_client, "kwargs", kwargs)
            or mongo_client
        ),
    )
    monkeypatch.setattr(runtime_module, "SearchClient", lambda *_args: object())
    monkeypatch.setattr(runtime_module, "AsyncAzureOpenAI", lambda **_kwargs: object())
    monkeypatch.setattr(
        runtime_module,
        "AzureOpenAIEmbeddingProvider",
        lambda *_args, **_kwargs: object(),
    )
    identity_module = ModuleType("azure.identity")
    identity_aio_module = ModuleType("azure.identity.aio")
    identity_module.DefaultAzureCredential = lambda **_kwargs: object()
    identity_aio_module.DefaultAzureCredential = lambda **_kwargs: object()
    monkeypatch.setitem(sys.modules, "azure.identity", identity_module)
    monkeypatch.setitem(sys.modules, "azure.identity.aio", identity_aio_module)

    resources = create_live_data_resources(
        FakeRedisManager(),
        mongo_uri="mongodb+srv://cluster.example/?authMechanism=MONGODB-OIDC",
        database_name="application_database",
        search_endpoint="https://search.example.test",
        search_index=runtime_module.SEARCH_INDEX_NAME,
        openai_endpoint="https://openai.example.test",
        embedding_deployment="embedding-test",
        account_collection=ACCOUNT_COLLECTION_NAME,
        referral_collection=REFERRAL_COLLECTION_NAME,
    )

    assert resources.mongo_client is mongo_client
    assert mongo_client.kwargs["authMechanism"] == "MONGODB-OIDC"
    assert mongo_client.kwargs["tz_aware"] is True


def test_authority_is_not_initialized_when_use_case_is_unregistered() -> None:
    state = SimpleNamespace(redis=FakeRedisManager())

    result = initialize_session_authority(state, registered=False)

    assert result is None
    assert state.midmarket_cards_session_authority is None


def test_registered_use_case_initializes_authority_from_shared_redis() -> None:
    state = SimpleNamespace(redis=FakeRedisManager())

    result = initialize_session_authority(
        state,
        registered=True,
        signing_key="phase-zero-test-signing-key-32-bytes-minimum",
        allowed_origins={"https://cards.example.test"},
    )

    assert isinstance(result, SessionAuthority)
    assert state.midmarket_cards_session_authority is result
    assert state.midmarket_cards_projection_store is not None


@pytest.mark.parametrize(
    ("signing_key", "allowed_origins"),
    [
        ("short", {"https://cards.example.test"}),
        ("phase-zero-test-signing-key-32-bytes-minimum", {"*"}),
    ],
)
def test_registered_use_case_fails_closed_on_insecure_configuration(
    signing_key: str,
    allowed_origins: set[str],
) -> None:
    state = SimpleNamespace(redis=FakeRedisManager())

    with pytest.raises(ValueError):
        initialize_session_authority(
            state,
            registered=True,
            signing_key=signing_key,
            allowed_origins=allowed_origins,
        )


@pytest.mark.asyncio
async def test_registered_data_resources_are_process_owned_and_closed() -> None:
    state = SimpleNamespace(redis=FakeRedisManager())
    mongo = Closeable()
    search = Closeable()
    embeddings = Closeable()
    async_credential = Closeable()
    sync_credential = SyncCloseable()
    fee_credits = object()
    data = SimpleNamespace(
        catalog=SimpleNamespace(list_safe=lambda: ["synthetic"]),
        fee_credits=fee_credits,
    )
    live = MidmarketCardsLiveResources(
        data=data,
        mongo_client=mongo,
        search_client=search,
        embedding_client=embeddings,
        sync_credential=sync_credential,
        async_credential=async_credential,
    )

    result = await initialize_data_resources(
        state,
        registered=True,
        resource_factory=lambda redis: live,
    )

    assert result is data
    assert state.midmarket_cards_data_resources is data
    assert state.midmarket_cards_demo_catalog.list_safe()
    assert state.midmarket_cards_fee_credit_store is fee_credits
    await close_data_resources(state)
    assert all(
        resource.closed
        for resource in (mongo, search, embeddings, async_credential, sync_credential)
    )
    assert state.midmarket_cards_live_resources is None


@pytest.mark.asyncio
async def test_unregistered_data_resources_do_not_call_factory() -> None:
    state = SimpleNamespace(redis=FakeRedisManager())

    result = await initialize_data_resources(
        state,
        registered=False,
        resource_factory=lambda redis: (_ for _ in ()).throw(AssertionError("unexpected")),
    )

    assert result is None
    assert state.midmarket_cards_data_resources is None
    assert state.midmarket_cards_demo_catalog is None
