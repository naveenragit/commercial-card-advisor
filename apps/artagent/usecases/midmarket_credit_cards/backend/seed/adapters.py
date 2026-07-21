"""Azure and MongoDB SDK adapters for the commercial-card seed workflow."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.search.documents.aio import SearchClient
from azure.search.documents.indexes.aio import SearchIndexClient
from azure.search.documents.indexes.models import SearchIndex
from azure.search.documents.models import VectorizedQuery
from openai import AsyncAzureOpenAI
from pymongo import ASCENDING, AsyncMongoClient, ReplaceOne
from pymongo.auth_oidc import OIDCCallback, OIDCCallbackContext, OIDCCallbackResult

from .specification import (
    ACCOUNT_COLLECTION_NAME,
    EMBEDDING_DIMENSIONS,
    REFERRAL_COLLECTION_NAME,
    SEARCH_INDEX_NAME,
)
from .workflow import SeedAuthorizationPendingError, SeedError

_DATABASE_TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"
_COGNITIVE_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"
_ACCOUNT_OWNER_INDEX = "midmarket_account_owner_uq"
_ACCOUNT_COMPANY_INDEX = "midmarket_account_company"
_REFERRAL_IDEMPOTENCY_INDEX = "midmarket_referral_owner_idempotency_uq"
_REFERRAL_CONSENT_INDEX = "midmarket_referral_owner_consent_uq"
_REFERRAL_SESSION_INDEX = "midmarket_referral_owner_session"
_REFERRAL_TTL_INDEX = "midmarket_referral_expiry_ttl"


class SyncTokenCredential(Protocol):
    def get_token(self, *scopes: str, **kwargs: Any) -> Any: ...


class AsyncTokenCredential(Protocol):
    async def get_token(self, *scopes: str, **kwargs: Any) -> Any: ...

    async def close(self) -> None: ...


class AzureIdentityOidcCallback(OIDCCallback):
    """Supply Entra tokens to PyMongo without native Mongo credentials."""

    def __init__(self, credential: SyncTokenCredential) -> None:
        self._credential = credential

    def fetch(self, context: OIDCCallbackContext) -> OIDCCallbackResult:
        del context
        token = self._credential.get_token(_DATABASE_TOKEN_SCOPE)
        return OIDCCallbackResult(access_token=token.token)


def validate_entra_mongo_uri(uri: str) -> str:
    """Reject userinfo and every Mongo authentication mechanism except Entra OIDC."""
    parsed = urlsplit(uri)
    if parsed.scheme not in {"mongodb", "mongodb+srv"} or not parsed.hostname:
        raise ValueError("MongoDB URI must use mongodb or mongodb+srv")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("MongoDB URI must not contain native credentials")
    query = {key.casefold(): values for key, values in parse_qs(parsed.query).items()}
    mechanisms = query.get("authmechanism", [])
    if len(mechanisms) != 1 or mechanisms[0].casefold() != "mongodb-oidc":
        raise ValueError("MongoDB URI must require MONGODB-OIDC authentication")
    return uri


def _raise_authorization_pending(exc: HttpResponseError) -> None:
    if exc.status_code in {401, 403}:
        raise SeedAuthorizationPendingError(
            "Azure data-plane authorization is not available yet"
        ) from exc
    raise exc


class AsyncMongoSeedStore:
    """Create and seed only the two allowlisted MongoDB collections."""

    def __init__(
        self,
        client: AsyncMongoClient[dict[str, Any]],
        *,
        database_name: str,
        account_collection: str = ACCOUNT_COLLECTION_NAME,
        referral_collection: str = REFERRAL_COLLECTION_NAME,
    ) -> None:
        if not database_name.strip():
            raise ValueError("MongoDB database name is required")
        if account_collection != ACCOUNT_COLLECTION_NAME:
            raise ValueError("Unexpected MongoDB account collection")
        if referral_collection != REFERRAL_COLLECTION_NAME:
            raise ValueError("Unexpected MongoDB referral collection")
        database = client[database_name]
        self._accounts = database[account_collection]
        self._referrals = database[referral_collection]

    async def ensure_indexes(self) -> None:
        await self._accounts.create_index(
            [("tenantId", ASCENDING), ("subjectId", ASCENDING), ("accountId", ASCENDING)],
            name=_ACCOUNT_OWNER_INDEX,
            unique=True,
        )
        await self._accounts.create_index(
            [("companyId", ASCENDING)],
            name=_ACCOUNT_COMPANY_INDEX,
        )
        await self._referrals.create_index(
            [("tenantId", ASCENDING), ("subjectId", ASCENDING), ("idempotencyKey", ASCENDING)],
            name=_REFERRAL_IDEMPOTENCY_INDEX,
            unique=True,
        )
        await self._referrals.create_index(
            [("tenantId", ASCENDING), ("subjectId", ASCENDING), ("consentEventId", ASCENDING)],
            name=_REFERRAL_CONSENT_INDEX,
            unique=True,
        )
        await self._referrals.create_index(
            [("tenantId", ASCENDING), ("subjectId", ASCENDING), ("sessionId", ASCENDING)],
            name=_REFERRAL_SESSION_INDEX,
        )
        await self._referrals.create_index(
            [("expiresAt", ASCENDING)],
            name=_REFERRAL_TTL_INDEX,
            expireAfterSeconds=0,
        )

    async def _index_map(self, collection: Any) -> dict[str, dict[str, Any]]:
        return {index["name"]: index async for index in await collection.list_indexes()}

    async def verify_indexes(self) -> bool:
        account_indexes = await self._index_map(self._accounts)
        referral_indexes = await self._index_map(self._referrals)
        account_owner = account_indexes.get(_ACCOUNT_OWNER_INDEX, {})
        account_company = account_indexes.get(_ACCOUNT_COMPANY_INDEX, {})
        referral_owner = referral_indexes.get(_REFERRAL_IDEMPOTENCY_INDEX, {})
        referral_consent = referral_indexes.get(_REFERRAL_CONSENT_INDEX, {})
        referral_session = referral_indexes.get(_REFERRAL_SESSION_INDEX, {})
        referral_ttl = referral_indexes.get(_REFERRAL_TTL_INDEX, {})
        return all(
            (
                account_owner.get("key")
                == {"tenantId": 1, "subjectId": 1, "accountId": 1},
                account_owner.get("unique") is True,
                account_company.get("key") == {"companyId": 1},
                referral_owner.get("key")
                == {"tenantId": 1, "subjectId": 1, "idempotencyKey": 1},
                referral_owner.get("unique") is True,
                referral_consent.get("key")
                == {"tenantId": 1, "subjectId": 1, "consentEventId": 1},
                referral_consent.get("unique") is True,
                referral_session.get("key")
                == {"tenantId": 1, "subjectId": 1, "sessionId": 1},
                referral_ttl.get("key") == {"expiresAt": 1},
                referral_ttl.get("expireAfterSeconds") == 0,
            )
        )

    async def upsert_accounts(self, documents: Sequence[dict[str, object]]) -> None:
        operations = [
            ReplaceOne({"_id": document["_id"]}, document, upsert=True)
            for document in documents
        ]
        if operations:
            await self._accounts.bulk_write(operations, ordered=True)

    async def count_accounts(self, dataset_version: str) -> int:
        return await self._accounts.count_documents({"datasetVersion": dataset_version})

    async def delete_accounts(self, dataset_version: str) -> int:
        result = await self._accounts.delete_many({"datasetVersion": dataset_version})
        return result.deleted_count


class AzureSearchSeedStore:
    """Own one product-only Search index and no other Search resources."""

    def __init__(
        self,
        index_client: SearchIndexClient,
        document_client: SearchClient,
        *,
        index_name: str = SEARCH_INDEX_NAME,
    ) -> None:
        if index_name != SEARCH_INDEX_NAME:
            raise ValueError("Unexpected Search index name")
        self._index_client = index_client
        self._documents = document_client
        self._index_name = index_name

    async def get_index(self, index_name: str) -> SearchIndex | None:
        if index_name != self._index_name:
            raise ValueError("Unexpected Search index name")
        try:
            return await self._index_client.get_index(index_name)
        except ResourceNotFoundError:
            return None
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)

    async def create_index(self, index: SearchIndex) -> None:
        if index.name != self._index_name:
            raise ValueError("Unexpected Search index name")
        try:
            await self._index_client.create_index(index)
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)

    async def upload_products(self, documents: Sequence[dict[str, object]]) -> None:
        try:
            results = await self._documents.upload_documents(documents=list(documents))
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)
        failed_count = sum(not result.succeeded for result in results)
        if failed_count:
            raise SeedError(f"Search product upload failed for {failed_count} documents")

    @staticmethod
    def _dataset_filter(dataset_version: str) -> str:
        escaped = dataset_version.replace("'", "''")
        return f"datasetVersion eq '{escaped}'"

    async def count_products(self, dataset_version: str) -> int:
        try:
            results = await self._documents.search(
                search_text="*",
                filter=self._dataset_filter(dataset_version),
                include_total_count=True,
                top=0,
            )
            return await results.get_count() or 0
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)

    async def verify_hybrid_query(
        self,
        *,
        query_text: str,
        query_vector: Sequence[float],
        dataset_version: str,
    ) -> bool:
        if len(query_vector) != EMBEDDING_DIMENSIONS:
            raise SeedError("Hybrid query vector has an incompatible dimension")
        vector_query = VectorizedQuery(
            vector=list(query_vector),
            k_nearest_neighbors=1,
            fields="searchVector",
        )
        combined_filter = f"active eq true and {self._dataset_filter(dataset_version)}"
        try:
            results = await self._documents.search(
                search_text=query_text,
                vector_queries=[vector_query],
                filter=combined_filter,
                select=["productId"],
                top=1,
            )
            async for _ in results:
                return True
            return False
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)

    async def delete_products(self, dataset_version: str) -> int:
        try:
            results = await self._documents.search(
                search_text="*",
                filter=self._dataset_filter(dataset_version),
                select=["productId"],
            )
            documents = [{"productId": result["productId"]} async for result in results]
            if not documents:
                return 0
            outcomes = await self._documents.delete_documents(documents=documents)
        except HttpResponseError as exc:
            _raise_authorization_pending(exc)
        failed_count = sum(not outcome.succeeded for outcome in outcomes)
        if failed_count:
            raise SeedError(f"Search product cleanup failed for {failed_count} documents")
        return len(outcomes)


class AzureOpenAIEmbeddingProvider:
    """Generate bounded vectors through an Entra-authenticated Azure OpenAI client."""

    def __init__(self, client: AsyncAzureOpenAI, *, deployment: str) -> None:
        if not deployment.strip():
            raise ValueError("Embedding deployment is required")
        self._client = client
        self._deployment = deployment

    async def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        if not texts or any(not text or len(text) > 4000 for text in texts):
            raise ValueError("Embedding inputs must be non-empty and at most 4000 characters")
        response = await self._client.embeddings.create(
            input=list(texts),
            model=self._deployment,
            dimensions=EMBEDDING_DIMENSIONS,
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        return [item.embedding for item in ordered]


@dataclass(slots=True)
class LiveSeedResources:
    """Process-owned live clients with one explicit async shutdown path."""

    mongo: AsyncMongoSeedStore
    search: AzureSearchSeedStore
    embeddings: AzureOpenAIEmbeddingProvider
    mongo_client: AsyncMongoClient[dict[str, Any]]
    search_index_client: SearchIndexClient
    search_document_client: SearchClient
    embedding_client: AsyncAzureOpenAI
    sync_credential: Any
    async_credential: AsyncTokenCredential

    async def close(self) -> None:
        await self.mongo_client.close()
        await self.search_index_client.close()
        await self.search_document_client.close()
        await self.embedding_client.close()
        await self.async_credential.close()
        close_sync = getattr(self.sync_credential, "close", None)
        if close_sync is not None:
            close_sync()


def create_live_seed_resources(
    *,
    mongo_uri: str,
    database_name: str,
    search_endpoint: str,
    openai_endpoint: str,
    embedding_deployment: str,
    managed_identity_client_id: str | None = None,
) -> LiveSeedResources:
    """Create Entra-only SDK clients; imports fail clearly when Identity is unavailable."""
    validate_entra_mongo_uri(mongo_uri)
    if not search_endpoint.startswith("https://") or not openai_endpoint.startswith("https://"):
        raise ValueError("Azure service endpoints must use HTTPS")
    try:
        from azure.identity import DefaultAzureCredential
        from azure.identity.aio import DefaultAzureCredential as AsyncDefaultAzureCredential
    except ImportError as exc:
        raise RuntimeError("azure-identity is required for live seeding") from exc

    credential_options = (
        {"managed_identity_client_id": managed_identity_client_id}
        if managed_identity_client_id
        else {}
    )
    sync_credential = DefaultAzureCredential(**credential_options)
    async_credential = AsyncDefaultAzureCredential(**credential_options)
    auth_callback = AzureIdentityOidcCallback(sync_credential)
    mongo_client: AsyncMongoClient[dict[str, Any]] = AsyncMongoClient(
        mongo_uri,
        retryWrites=False,
        authMechanism="MONGODB-OIDC",
        authMechanismProperties={"OIDC_CALLBACK": auth_callback},
    )
    search_index_client = SearchIndexClient(search_endpoint, async_credential)
    search_document_client = SearchClient(
        search_endpoint,
        SEARCH_INDEX_NAME,
        async_credential,
    )

    async def azure_ad_token_provider() -> str:
        token = await async_credential.get_token(_COGNITIVE_TOKEN_SCOPE)
        return token.token

    embedding_client = AsyncAzureOpenAI(
        azure_endpoint=openai_endpoint,
        azure_ad_token_provider=azure_ad_token_provider,
        api_version="2024-10-21",
    )
    return LiveSeedResources(
        mongo=AsyncMongoSeedStore(mongo_client, database_name=database_name),
        search=AzureSearchSeedStore(search_index_client, search_document_client),
        embeddings=AzureOpenAIEmbeddingProvider(
            embedding_client,
            deployment=embedding_deployment,
        ),
        mongo_client=mongo_client,
        search_index_client=search_index_client,
        search_document_client=search_document_client,
        embedding_client=embedding_client,
        sync_credential=sync_credential,
        async_credential=async_credential,
    )


__all__ = [
    "AsyncMongoSeedStore",
    "AzureIdentityOidcCallback",
    "AzureOpenAIEmbeddingProvider",
    "AzureSearchSeedStore",
    "LiveSeedResources",
    "create_live_seed_resources",
    "validate_entra_mongo_uri",
]