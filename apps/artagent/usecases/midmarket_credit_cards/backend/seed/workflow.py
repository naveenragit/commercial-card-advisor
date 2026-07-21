"""Async lifecycle for idempotent MongoDB and Azure AI Search seeding."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, TypeVar

from azure.search.documents.indexes.models import SearchIndex

from ..domain.datasets import CuratedDataset
from .specification import (
    SeedPlan,
    build_account_documents,
    build_search_documents,
    build_search_index,
    build_seed_plan,
    canonical_product_text,
    search_index_signature,
)


class SeedError(RuntimeError):
    """Base error for safe seed failures."""


class SeedAuthorizationPendingError(SeedError):
    """An Entra data-plane role assignment has not propagated yet."""


class SearchSchemaMismatchError(SeedError):
    """The physical POC index cannot be changed safely in place."""


class SeedVerificationError(SeedError):
    """Seeded data failed a count, index, or hybrid-query check."""


@dataclass(frozen=True, slots=True)
class SeedResult:
    """Non-sensitive result suitable for logs and command output."""

    mode: str
    plan: SeedPlan
    mongo_count: int | None = None
    search_count: int | None = None
    hybrid_query_verified: bool | None = None
    deleted_account_count: int = 0
    deleted_product_count: int = 0


class MongoSeedStore(Protocol):
    async def ensure_indexes(self) -> None: ...

    async def verify_indexes(self) -> bool: ...

    async def upsert_accounts(self, documents: Sequence[dict[str, object]]) -> None: ...

    async def count_accounts(self, dataset_version: str) -> int: ...

    async def delete_accounts(self, dataset_version: str) -> int: ...


class SearchSeedStore(Protocol):
    async def get_index(self, index_name: str) -> SearchIndex | None: ...

    async def create_index(self, index: SearchIndex) -> None: ...

    async def upload_products(self, documents: Sequence[dict[str, object]]) -> None: ...

    async def count_products(self, dataset_version: str) -> int: ...

    async def verify_hybrid_query(
        self,
        *,
        query_text: str,
        query_vector: Sequence[float],
        dataset_version: str,
    ) -> bool: ...

    async def delete_products(self, dataset_version: str) -> int: ...


class EmbeddingProvider(Protocol):
    async def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...


_ResultT = TypeVar("_ResultT")
_Sleep = Callable[[float], Awaitable[None]]


async def _with_authorization_retry(
    operation: Callable[[], Awaitable[_ResultT]],
    *,
    attempts: int,
    delay_seconds: float,
    sleep: _Sleep,
) -> _ResultT:
    for attempt in range(1, attempts + 1):
        try:
            return await operation()
        except SeedAuthorizationPendingError:
            if attempt == attempts:
                raise
            await sleep(delay_seconds * attempt)
    raise AssertionError("Authorization retry loop completed without a result")


def _require_compatible_index(actual: SearchIndex | None, expected: SearchIndex) -> bool:
    if actual is None:
        return False
    if search_index_signature(actual) != search_index_signature(expected):
        raise SearchSchemaMismatchError(
            "Search index schema is incompatible. Create a versioned replacement index, "
            "update configuration, reseed, verify, and then retire the old index."
        )
    return True


async def _get_or_create_index(
    search: SearchSeedStore,
    expected: SearchIndex,
    *,
    retry_attempts: int,
    retry_delay_seconds: float,
    sleep: _Sleep,
) -> None:
    actual = await _with_authorization_retry(
        lambda: search.get_index(expected.name),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    if _require_compatible_index(actual, expected):
        return
    await _with_authorization_retry(
        lambda: search.create_index(expected),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )


async def _verify(
    *,
    plan: SeedPlan,
    dataset: CuratedDataset,
    mongo: MongoSeedStore,
    search: SearchSeedStore,
    query_vector: Sequence[float],
    retry_attempts: int,
    retry_delay_seconds: float,
    sleep: _Sleep,
) -> SeedResult:
    mongo_indexes_valid = await mongo.verify_indexes()
    mongo_count = await mongo.count_accounts(plan.dataset_version)
    search_count = await _with_authorization_retry(
        lambda: search.count_products(plan.dataset_version),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    hybrid_query_verified = await _with_authorization_retry(
        lambda: search.verify_hybrid_query(
            query_text=canonical_product_text(dataset.products[0]),
            query_vector=query_vector,
            dataset_version=plan.dataset_version,
        ),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    if not mongo_indexes_valid:
        raise SeedVerificationError("MongoDB seed indexes are missing or incompatible")
    if mongo_count != plan.account_count or search_count != plan.product_count:
        raise SeedVerificationError("Seeded record counts do not match the curated manifest")
    if not hybrid_query_verified:
        raise SeedVerificationError("Search hybrid query verification failed")
    return SeedResult(
        mode="verified",
        plan=plan,
        mongo_count=mongo_count,
        search_count=search_count,
        hybrid_query_verified=True,
    )


async def seed_dataset(
    *,
    environment: str,
    dataset: CuratedDataset,
    mongo: MongoSeedStore,
    search: SearchSeedStore,
    embeddings: EmbeddingProvider,
    embedding_deployment: str,
    retry_attempts: int = 6,
    retry_delay_seconds: float = 5.0,
    sleep: _Sleep = asyncio.sleep,
) -> SeedResult:
    """Create data-plane assets, idempotently seed documents, and verify them."""
    plan = build_seed_plan(environment, dataset)
    expected_index = build_search_index(plan.index_name)
    await _get_or_create_index(
        search,
        expected_index,
        retry_attempts=retry_attempts,
        retry_delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    await mongo.ensure_indexes()

    product_texts = [canonical_product_text(product) for product in dataset.products]
    product_vectors = await embeddings.embed(product_texts)
    if len(product_vectors) != len(dataset.products):
        raise SeedError("Embedding result count does not match the curated product count")
    vectors_by_id = {
        product.product_id: list(vector)
        for product, vector in zip(dataset.products, product_vectors, strict=True)
    }
    account_documents = build_account_documents(dataset)
    product_documents = build_search_documents(
        dataset,
        embedding_deployment=embedding_deployment,
        embeddings=vectors_by_id,
    )
    await mongo.upsert_accounts(account_documents)
    await _with_authorization_retry(
        lambda: search.upload_products(product_documents),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    return await _verify(
        plan=plan,
        dataset=dataset,
        mongo=mongo,
        search=search,
        query_vector=product_vectors[0],
        retry_attempts=retry_attempts,
        retry_delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )


async def verify_dataset(
    *,
    environment: str,
    dataset: CuratedDataset,
    mongo: MongoSeedStore,
    search: SearchSeedStore,
    embeddings: EmbeddingProvider,
    retry_attempts: int = 6,
    retry_delay_seconds: float = 5.0,
    sleep: _Sleep = asyncio.sleep,
) -> SeedResult:
    """Verify deployed schema, indexes, counts, and one non-mutating hybrid query."""
    plan = build_seed_plan(environment, dataset)
    actual_index = await _with_authorization_retry(
        lambda: search.get_index(plan.index_name),
        attempts=retry_attempts,
        delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )
    if actual_index is None:
        raise SeedVerificationError("Search index does not exist")
    _require_compatible_index(actual_index, build_search_index(plan.index_name))
    query_vector = (await embeddings.embed([canonical_product_text(dataset.products[0])]))[0]
    return await _verify(
        plan=plan,
        dataset=dataset,
        mongo=mongo,
        search=search,
        query_vector=query_vector,
        retry_attempts=retry_attempts,
        retry_delay_seconds=retry_delay_seconds,
        sleep=sleep,
    )


async def cleanup_dataset(
    *,
    environment: str,
    dataset: CuratedDataset,
    mongo: MongoSeedStore,
    search: SearchSeedStore,
    dataset_version: str,
    confirmed: bool,
) -> SeedResult:
    """Delete only documents carrying one explicit curated dataset version."""
    plan = build_seed_plan(environment, dataset)
    if dataset_version != plan.dataset_version:
        raise SeedError("Cleanup dataset version does not match the curated manifest")
    if not confirmed:
        return SeedResult(mode="cleanup-dry-run", plan=plan)
    deleted_account_count = await mongo.delete_accounts(dataset_version)
    deleted_product_count = await search.delete_products(dataset_version)
    return SeedResult(
        mode="cleanup",
        plan=plan,
        deleted_account_count=deleted_account_count,
        deleted_product_count=deleted_product_count,
    )


def dry_run(environment: str, dataset: CuratedDataset) -> SeedResult:
    """Validate source data and return the exact non-sensitive execution plan."""
    return SeedResult(mode="dry-run", plan=build_seed_plan(environment, dataset))


__all__ = [
    "EmbeddingProvider",
    "MongoSeedStore",
    "SearchSchemaMismatchError",
    "SearchSeedStore",
    "SeedAuthorizationPendingError",
    "SeedError",
    "SeedResult",
    "SeedVerificationError",
    "cleanup_dataset",
    "dry_run",
    "seed_dataset",
    "verify_dataset",
]