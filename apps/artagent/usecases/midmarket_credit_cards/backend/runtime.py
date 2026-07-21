"""Runtime initialization for the mid-market commercial cards backend."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from apps.artagent.backend.config import (
    ALLOWED_ORIGINS,
    AZURE_CLIENT_ID,
    AZURE_COSMOS_CONNECTION_STRING,
    AZURE_COSMOS_DATABASE_NAME,
    AZURE_OPENAI_ENDPOINT,
    MIDMARKET_CARDS_ACCOUNT_COLLECTION,
    MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY,
    MIDMARKET_CARDS_CAPABILITY_TTL_SECONDS,
    MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT,
    MIDMARKET_CARDS_REFERRAL_COLLECTION,
    MIDMARKET_CARDS_REGISTERED,
    MIDMARKET_CARDS_SEARCH_CANDIDATE_COUNT,
    MIDMARKET_CARDS_SEARCH_ENDPOINT,
    MIDMARKET_CARDS_SEARCH_INDEX,
    MIDMARKET_CARDS_SEARCH_TIMEOUT_SECONDS,
    MIDMARKET_CARDS_SESSION_TTL_SECONDS,
)
from azure.search.documents.aio import SearchClient
from openai import AsyncAzureOpenAI
from pymongo import AsyncMongoClient

from .infrastructure.account_repository import AccountRepository
from .infrastructure.demo_catalog import DemoCompanyCatalog
from .infrastructure.referral_repository import ReferralRepository
from .infrastructure.search_repository import ProductSearchRepository
from .infrastructure.session_resources import (
    RedisConsentStore,
    RedisFeeCreditStore,
    RedisRecommendationStore,
)
from .projection import RedisProjectionStore
from .proxy_security import ProxyAssertionAuthority
from .resources import MidmarketCardsDataResources
from .seed.adapters import (
    AzureIdentityOidcCallback,
    AzureOpenAIEmbeddingProvider,
    validate_entra_mongo_uri,
)
from .seed.specification import (
    ACCOUNT_COLLECTION_NAME,
    REFERRAL_COLLECTION_NAME,
    SEARCH_INDEX_NAME,
)
from .session_security import RedisSessionBindingStore, SessionAuthority
from .voice_lease import RedisVoiceSessionLease

_COGNITIVE_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"
_MONGO_COLLECTION_ALLOWLIST = frozenset({ACCOUNT_COLLECTION_NAME, REFERRAL_COLLECTION_NAME})


@dataclass(frozen=True, slots=True)
class MongoRuntimeScope:
    """Resolve only the configured application database and fixed vertical collections."""

    database_name: str

    def __post_init__(self) -> None:
        if not self.database_name.strip():
            raise ValueError("MongoDB database name is required")

    def collection(
        self,
        mongo_client: Any,
        *,
        database_name: str,
        collection_name: str,
    ) -> Any:
        """Return an allowlisted collection without exposing enumeration helpers."""
        if database_name != self.database_name:
            raise ValueError("MongoDB database is outside the runtime allowlist")
        if collection_name not in _MONGO_COLLECTION_ALLOWLIST:
            raise ValueError("MongoDB collection is outside the runtime allowlist")
        return mongo_client[database_name][collection_name]


@dataclass(slots=True)
class MidmarketCardsLiveResources:
    """Process-owned repositories and SDK clients with one shutdown path."""

    data: MidmarketCardsDataResources
    mongo_client: Any
    search_client: Any
    embedding_client: Any
    sync_credential: Any
    async_credential: Any

    async def close(self) -> None:
        await self.mongo_client.close()
        await self.search_client.close()
        await self.embedding_client.close()
        await self.async_credential.close()
        close_sync = getattr(self.sync_credential, "close", None)
        if close_sync is not None:
            close_sync()


def create_live_data_resources(
    redis_manager: Any,
    *,
    mongo_uri: str = AZURE_COSMOS_CONNECTION_STRING,
    database_name: str = AZURE_COSMOS_DATABASE_NAME,
    search_endpoint: str = MIDMARKET_CARDS_SEARCH_ENDPOINT,
    search_index: str = MIDMARKET_CARDS_SEARCH_INDEX,
    openai_endpoint: str = AZURE_OPENAI_ENDPOINT,
    embedding_deployment: str = MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT,
    account_collection: str = MIDMARKET_CARDS_ACCOUNT_COLLECTION,
    referral_collection: str = MIDMARKET_CARDS_REFERRAL_COLLECTION,
    candidate_count: int = MIDMARKET_CARDS_SEARCH_CANDIDATE_COUNT,
    search_timeout_seconds: float = MIDMARKET_CARDS_SEARCH_TIMEOUT_SECONDS,
    managed_identity_client_id: str = AZURE_CLIENT_ID,
) -> MidmarketCardsLiveResources:
    """Create one Entra-only client set for the registered application process."""
    validate_entra_mongo_uri(mongo_uri)
    mongo_scope = MongoRuntimeScope(database_name)
    if not search_endpoint.startswith("https://") or not openai_endpoint.startswith("https://"):
        raise ValueError("Azure data endpoints must use HTTPS")
    if search_index != SEARCH_INDEX_NAME:
        raise ValueError("Unexpected product Search index")
    if account_collection != ACCOUNT_COLLECTION_NAME:
        raise ValueError("Unexpected account collection")
    if referral_collection != REFERRAL_COLLECTION_NAME:
        raise ValueError("Unexpected referral collection")
    try:
        from azure.identity import DefaultAzureCredential
        from azure.identity.aio import DefaultAzureCredential as AsyncDefaultAzureCredential
    except ImportError as exc:
        raise RuntimeError("azure-identity is required for mid-market cards runtime") from exc

    credential_options = (
        {"managed_identity_client_id": managed_identity_client_id}
        if managed_identity_client_id
        else {}
    )
    sync_credential = DefaultAzureCredential(**credential_options)
    async_credential = AsyncDefaultAzureCredential(**credential_options)
    mongo_client = AsyncMongoClient(
        mongo_uri,
        retryWrites=False,
        tz_aware=True,
        authMechanism="MONGODB-OIDC",
        authMechanismProperties={
            "OIDC_CALLBACK": AzureIdentityOidcCallback(sync_credential),
        },
    )
    accounts_collection = mongo_scope.collection(
        mongo_client,
        database_name=database_name,
        collection_name=account_collection,
    )
    referrals_collection = mongo_scope.collection(
        mongo_client,
        database_name=database_name,
        collection_name=referral_collection,
    )
    search_client = SearchClient(search_endpoint, search_index, async_credential)

    async def azure_ad_token_provider() -> str:
        token = await async_credential.get_token(_COGNITIVE_TOKEN_SCOPE)
        return token.token

    embedding_client = AsyncAzureOpenAI(
        azure_endpoint=openai_endpoint,
        azure_ad_token_provider=azure_ad_token_provider,
        api_version="2024-10-21",
    )
    embeddings = AzureOpenAIEmbeddingProvider(
        embedding_client,
        deployment=embedding_deployment,
    )
    data = MidmarketCardsDataResources(
        catalog=DemoCompanyCatalog.load(),
        accounts=AccountRepository(accounts_collection),
        fee_credits=RedisFeeCreditStore(
            redis_manager,
            ttl_seconds=MIDMARKET_CARDS_SESSION_TTL_SECONDS,
        ),
        products=ProductSearchRepository(
            search_client,
            embeddings,
            candidate_count=candidate_count,
            timeout_seconds=search_timeout_seconds,
        ),
        recommendations=RedisRecommendationStore(redis_manager),
        consents=RedisConsentStore(redis_manager),
        referrals=ReferralRepository(referrals_collection),
    )
    return MidmarketCardsLiveResources(
        data=data,
        mongo_client=mongo_client,
        search_client=search_client,
        embedding_client=embedding_client,
        sync_credential=sync_credential,
        async_credential=async_credential,
    )


async def initialize_data_resources(
    app_state: Any,
    *,
    registered: bool = MIDMARKET_CARDS_REGISTERED,
    resource_factory: Callable[[Any], MidmarketCardsLiveResources] | None = None,
) -> MidmarketCardsDataResources | None:
    """Initialize the validated selector catalog and live process-owned repositories."""
    if not registered:
        app_state.midmarket_cards_demo_catalog = None
        app_state.midmarket_cards_data_resources = None
        app_state.midmarket_cards_fee_credit_store = None
        app_state.midmarket_cards_live_resources = None
        return None
    redis_manager = getattr(app_state, "redis", None)
    if redis_manager is None:
        raise RuntimeError("Shared Redis manager is unavailable")
    factory = resource_factory or create_live_data_resources
    live = factory(redis_manager)
    app_state.midmarket_cards_demo_catalog = live.data.catalog
    app_state.midmarket_cards_data_resources = live.data
    app_state.midmarket_cards_fee_credit_store = live.data.fee_credits
    app_state.midmarket_cards_live_resources = live
    return live.data


async def close_data_resources(app_state: Any) -> None:
    """Close the process-owned SDK clients initialized for this vertical."""
    live = getattr(app_state, "midmarket_cards_live_resources", None)
    if isinstance(live, MidmarketCardsLiveResources):
        await live.close()
    app_state.midmarket_cards_live_resources = None


def initialize_session_authority(
    app_state: Any,
    *,
    registered: bool = MIDMARKET_CARDS_REGISTERED,
    signing_key: str = MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY,
    allowed_origins: list[str] | set[str] | frozenset[str] = ALLOWED_ORIGINS,
    session_ttl_seconds: int = MIDMARKET_CARDS_SESSION_TTL_SECONDS,
    capability_ttl_seconds: int = MIDMARKET_CARDS_CAPABILITY_TTL_SECONDS,
) -> SessionAuthority | None:
    """Initialize the authority from validated settings and the shared Redis manager."""
    if not registered:
        app_state.midmarket_cards_session_authority = None
        app_state.midmarket_cards_proxy_assertion_authority = None
        app_state.midmarket_cards_projection_store = None
        app_state.midmarket_cards_voice_lease = None
        return None
    if "*" in allowed_origins:
        raise ValueError("Registered mid-market cards requires exact allowed origins")

    redis_manager = getattr(app_state, "redis", None)
    if redis_manager is None:
        raise RuntimeError("Shared Redis manager is unavailable")

    authority = SessionAuthority(
        RedisSessionBindingStore(redis_manager),
        signing_key=signing_key,
        allowed_origins=set(allowed_origins),
        session_ttl_seconds=session_ttl_seconds,
        capability_ttl_seconds=capability_ttl_seconds,
    )
    app_state.midmarket_cards_session_authority = authority
    app_state.midmarket_cards_proxy_assertion_authority = ProxyAssertionAuthority(signing_key)
    app_state.midmarket_cards_projection_store = RedisProjectionStore(redis_manager)
    app_state.midmarket_cards_voice_lease = RedisVoiceSessionLease(
        redis_manager,
        ttl_seconds=session_ttl_seconds,
    )
    return authority


__all__ = [
    "MidmarketCardsLiveResources",
    "MongoRuntimeScope",
    "close_data_resources",
    "create_live_data_resources",
    "initialize_data_resources",
    "initialize_session_authority",
]
