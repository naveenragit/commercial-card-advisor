from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest
from bson import BSON

from apps.artagent.usecases.midmarket_credit_cards.backend.domain.datasets import (
    CuratedDataset,
    load_curated_dataset,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.adapters import (
    AsyncMongoSeedStore,
    validate_entra_mongo_uri,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.specification import (
    EMBEDDING_DIMENSIONS,
    build_account_documents,
    build_search_documents,
    build_search_index,
    build_seed_plan,
    search_index_signature,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.adapters import (
    AzureSearchSeedStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.seed.workflow import (
    SearchSchemaMismatchError,
    SeedAuthorizationPendingError,
    SeedError,
    cleanup_dataset,
    dry_run,
    seed_dataset,
    verify_dataset,
)


class FakeEmbeddingProvider:
    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[float(index)] * EMBEDDING_DIMENSIONS for index, _ in enumerate(texts)]


class FakeMongoSeedStore:
    def __init__(self) -> None:
        self.documents: dict[str, dict[str, object]] = {}
        self.indexes_ready = False
        self.ensure_calls = 0
        self.upsert_calls = 0

    async def ensure_indexes(self) -> None:
        self.ensure_calls += 1
        self.indexes_ready = True

    async def verify_indexes(self) -> bool:
        return self.indexes_ready

    async def upsert_accounts(self, documents: list[dict[str, object]]) -> None:
        self.upsert_calls += 1
        for document in documents:
            self.documents[str(document["_id"])] = deepcopy(document)

    async def count_accounts(self, dataset_version: str) -> int:
        return sum(
            document["datasetVersion"] == dataset_version
            for document in self.documents.values()
        )

    async def delete_accounts(self, dataset_version: str) -> int:
        keys = [
            key
            for key, document in self.documents.items()
            if document["datasetVersion"] == dataset_version
        ]
        for key in keys:
            del self.documents[key]
        return len(keys)


class FakeSearchSeedStore:
    def __init__(self) -> None:
        self.index = None
        self.documents: dict[str, dict[str, object]] = {}
        self.create_calls = 0
        self.upload_calls = 0
        self.get_authorization_failures = 0

    async def get_index(self, index_name: str):
        if self.get_authorization_failures:
            self.get_authorization_failures -= 1
            raise SeedAuthorizationPendingError("authorization pending")
        if self.index is not None:
            assert self.index.name == index_name
        return self.index

    async def create_index(self, index) -> None:
        self.create_calls += 1
        self.index = index

    async def upload_products(self, documents: list[dict[str, object]]) -> None:
        self.upload_calls += 1
        for document in documents:
            self.documents[str(document["productId"])] = deepcopy(document)

    async def count_products(self, dataset_version: str) -> int:
        return sum(
            document["datasetVersion"] == dataset_version
            for document in self.documents.values()
        )

    async def verify_hybrid_query(
        self,
        *,
        query_text: str,
        query_vector: list[float],
        dataset_version: str,
    ) -> bool:
        return bool(
            query_text
            and len(query_vector) == EMBEDDING_DIMENSIONS
            and await self.count_products(dataset_version)
        )

    async def delete_products(self, dataset_version: str) -> int:
        keys = [
            key
            for key, document in self.documents.items()
            if document["datasetVersion"] == dataset_version
        ]
        for key in keys:
            del self.documents[key]
        return len(keys)


@pytest.fixture
def curated_dataset() -> CuratedDataset:
    return load_curated_dataset()


def test_seed_plan_and_documents_are_deterministic_and_bson_safe(
    curated_dataset: CuratedDataset,
) -> None:
    first = build_seed_plan("dev", curated_dataset)
    second = build_seed_plan("development", curated_dataset)
    assert first == second
    assert dry_run("demo", curated_dataset).mode == "dry-run"
    assert all(BSON.encode(document) for document in build_account_documents(curated_dataset))

    embeddings = {
        product.product_id: [0.0] * EMBEDDING_DIMENSIONS
        for product in curated_dataset.products
    }
    documents = build_search_documents(
        curated_dataset,
        embedding_deployment="embedding-test",
        embeddings=embeddings,
    )
    fields = {field.name: field for field in build_search_index().fields}
    assert set(documents[0]) == set(fields)
    assert all(
        str(fields[name].type).startswith("Collection(")
        for name, value in documents[0].items()
        if isinstance(value, list)
    )
    assert all(document["termsVersion"] for document in documents)


def test_search_index_contract_pins_nonretrievable_cosine_vector() -> None:
    signature = search_index_signature(build_search_index())
    fields = {field["name"]: field for field in signature["fields"]}
    vector = next(field for field in signature["fields"] if field["name"] == "searchVector")
    search_text = next(field for field in signature["fields"] if field["name"] == "searchText")
    assert signature["algorithms"] == [
        {"name": "midmarket-cards-hnsw", "kind": "hnsw", "metric": "cosine"}
    ]
    assert vector["dimensions"] == EMBEDDING_DIMENSIONS
    assert vector["hidden"] is True
    assert vector["stored"] is False
    assert search_text["hidden"] is True
    for field_name in ("rewardDetails", "feeDetails", "travelBenefits", "protectionBenefits"):
        assert fields[field_name]["filterable"] is True
        assert fields[field_name]["facetable"] is True


def test_search_index_signature_normalizes_service_stored_default() -> None:
    expected = build_search_index()
    round_tripped = build_search_index()
    for field in round_tripped.fields:
        if field.stored is None:
            field.stored = True

    assert search_index_signature(round_tripped) == search_index_signature(expected)


@pytest.mark.asyncio
async def test_search_seed_store_awaits_async_product_count() -> None:
    class AsyncCountResults:
        async def get_count(self) -> int:
            return 8

    class SearchClient:
        async def search(self, **kwargs):
            assert kwargs == {
                "search_text": "*",
                "filter": "datasetVersion eq '1.0.0'",
                "include_total_count": True,
                "top": 0,
            }
            return AsyncCountResults()

    store = AzureSearchSeedStore(object(), SearchClient())

    assert await store.count_products("1.0.0") == 8


@pytest.mark.asyncio
async def test_repeated_seed_is_idempotent(curated_dataset: CuratedDataset) -> None:
    mongo = FakeMongoSeedStore()
    search = FakeSearchSeedStore()
    embeddings = FakeEmbeddingProvider()

    first = await seed_dataset(
        environment="poc",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=embeddings,
        embedding_deployment="embedding-test",
    )
    second = await seed_dataset(
        environment="poc",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=embeddings,
        embedding_deployment="embedding-test",
    )

    assert first.mongo_count == second.mongo_count == 5
    assert first.search_count == second.search_count == 20
    assert len(mongo.documents) == 5
    assert len(search.documents) == 20
    assert search.create_calls == 1
    assert mongo.ensure_calls == 2
    assert embeddings.calls == 2


@pytest.mark.asyncio
async def test_schema_mismatch_fails_before_embedding_or_writes(
    curated_dataset: CuratedDataset,
) -> None:
    mongo = FakeMongoSeedStore()
    search = FakeSearchSeedStore()
    search.index = build_search_index()
    search.index.fields[0].filterable = False
    embeddings = FakeEmbeddingProvider()

    with pytest.raises(SearchSchemaMismatchError, match="versioned replacement index"):
        await seed_dataset(
            environment="test",
            dataset=curated_dataset,
            mongo=mongo,
            search=search,
            embeddings=embeddings,
            embedding_deployment="embedding-test",
        )

    assert embeddings.calls == 0
    assert mongo.ensure_calls == 0
    assert search.upload_calls == 0


@pytest.mark.asyncio
async def test_authorization_retry_is_bounded(curated_dataset: CuratedDataset) -> None:
    mongo = FakeMongoSeedStore()
    search = FakeSearchSeedStore()
    search.get_authorization_failures = 2
    delays: list[float] = []

    async def record_delay(delay: float) -> None:
        delays.append(delay)

    result = await seed_dataset(
        environment="test",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=FakeEmbeddingProvider(),
        embedding_deployment="embedding-test",
        retry_attempts=3,
        retry_delay_seconds=0.25,
        sleep=record_delay,
    )

    assert result.hybrid_query_verified is True
    assert delays == [0.25, 0.5]


@pytest.mark.asyncio
async def test_verify_only_performs_no_writes(curated_dataset: CuratedDataset) -> None:
    mongo = FakeMongoSeedStore()
    search = FakeSearchSeedStore()
    embeddings = FakeEmbeddingProvider()
    await seed_dataset(
        environment="demo",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=embeddings,
        embedding_deployment="embedding-test",
    )
    ensure_calls = mongo.ensure_calls
    upsert_calls = mongo.upsert_calls
    upload_calls = search.upload_calls

    result = await verify_dataset(
        environment="demo",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=embeddings,
    )

    assert result.mode == "verified"
    assert mongo.ensure_calls == ensure_calls
    assert mongo.upsert_calls == upsert_calls
    assert search.upload_calls == upload_calls


@pytest.mark.asyncio
async def test_cleanup_is_dry_run_and_dataset_version_targeted(
    curated_dataset: CuratedDataset,
) -> None:
    mongo = FakeMongoSeedStore()
    search = FakeSearchSeedStore()
    await seed_dataset(
        environment="demo",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        embeddings=FakeEmbeddingProvider(),
        embedding_deployment="embedding-test",
    )

    dry_result = await cleanup_dataset(
        environment="demo",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        dataset_version="2.1.0",
        confirmed=False,
    )
    assert dry_result.mode == "cleanup-dry-run"
    assert len(mongo.documents) == 5
    assert len(search.documents) == 20

    with pytest.raises(SeedError, match="does not match"):
        await cleanup_dataset(
            environment="demo",
            dataset=curated_dataset,
            mongo=mongo,
            search=search,
            dataset_version="0.0.0",
            confirmed=True,
        )

    result = await cleanup_dataset(
        environment="demo",
        dataset=curated_dataset,
        mongo=mongo,
        search=search,
        dataset_version="2.1.0",
        confirmed=True,
    )
    assert result.deleted_account_count == 5
    assert result.deleted_product_count == 20


def test_embedding_validation_does_not_disclose_product_ids(
    curated_dataset: CuratedDataset,
) -> None:
    embeddings = {
        product.product_id: [0.0] * EMBEDDING_DIMENSIONS
        for product in curated_dataset.products
    }
    disclosed_id = curated_dataset.products[0].product_id
    embeddings[disclosed_id] = [0.0]

    with pytest.raises(ValueError) as error:
        build_search_documents(
            curated_dataset,
            embedding_deployment="embedding-test",
            embeddings=embeddings,
        )
    assert disclosed_id not in str(error.value)


@pytest.mark.parametrize(
    "uri",
    [
        "mongodb+srv://user:password@cluster.example/?authMechanism=MONGODB-OIDC",
        "mongodb+srv://cluster.example/?authMechanism=SCRAM-SHA-256",
        "mongodb+srv://cluster.example/",
    ],
)
def test_mongo_uri_rejects_native_credentials_and_non_oidc_auth(uri: str) -> None:
    with pytest.raises(ValueError):
        validate_entra_mongo_uri(uri)


class FakeIndexCursor:
    def __init__(self, indexes: list[dict[str, object]]) -> None:
        self._iterator = iter(indexes)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iterator)
        except StopIteration as exc:
            raise StopAsyncIteration from exc


class FakeCollection:
    def __init__(self) -> None:
        self.indexes: dict[str, dict[str, object]] = {}

    async def create_index(self, keys, *, name: str, **options: object) -> str:
        self.indexes[name] = {"name": name, "key": dict(keys), **options}
        return name

    async def list_indexes(self) -> FakeIndexCursor:
        return FakeIndexCursor(list(self.indexes.values()))


class FakeDatabase:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


class FakeMongoClient:
    def __init__(self) -> None:
        self.databases: dict[str, FakeDatabase] = {}

    def __getitem__(self, name: str) -> FakeDatabase:
        return self.databases.setdefault(name, FakeDatabase())


@pytest.mark.asyncio
async def test_mongo_adapter_creates_owner_unique_and_bson_ttl_indexes() -> None:
    client = FakeMongoClient()
    store = AsyncMongoSeedStore(client, database_name="audioagentdb")  # type: ignore[arg-type]

    await store.ensure_indexes()

    assert await store.verify_indexes() is True
    referrals = client["audioagentdb"]["midmarket_card_referrals"].indexes
    ttl = referrals["midmarket_referral_expiry_ttl"]
    assert ttl["key"] == {"expiresAt": 1}
    assert ttl["expireAfterSeconds"] == 0
    assert referrals["midmarket_referral_owner_idempotency_uq"]["unique"] is True
    assert referrals["midmarket_referral_owner_consent_uq"]["unique"] is True