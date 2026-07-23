"""Owner-bound session creation for the mid-market commercial cards use case."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import urlencode

from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.demo_catalog import (
    DemoCompanyCatalog,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.infrastructure.session_resources import (
    RedisFeeCreditStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection import (
    ProjectionCursorError,
    RedisProjectionStore,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.projection_metrics import (
    get_projection_metrics,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.proxy_security import (
    ProxyAssertionAuthority,
)
from apps.artagent.usecases.midmarket_credit_cards.backend.session_security import (
    OrchestrationMode,
    Principal,
    SessionAuthority,
    SessionAuthorizationError,
    SessionChannel,
)
from apps.artagent.usecases.midmarket_credit_cards.exposure import (
    is_midmarket_cards_exposed,
)
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from utils.ml_logging import get_logger

from .errors import ERROR_RESPONSES, MidmarketCardsApiRoute

router = APIRouter(route_class=MidmarketCardsApiRoute, responses=ERROR_RESPONSES)
logger = get_logger(__name__)
_PROJECTION_HEARTBEAT_SECONDS = 0.5


def _to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(word.capitalize() for word in rest)


class ApiModel(BaseModel):
    """Base API model using the frontend's camel-case wire convention."""

    model_config = ConfigDict(
        alias_generator=_to_camel,
        extra="forbid",
        populate_by_name=True,
    )


class CreateSessionRequest(ApiModel):
    """Trusted inputs used to create one commercial-card voice session."""

    account_id: str = Field(min_length=1, max_length=128)
    orchestration_mode: OrchestrationMode


class ChannelCapabilities(ApiModel):
    """Short-lived capabilities scoped to independent browser channels."""

    voice: str
    projection: str


class CreateSessionResponse(ApiModel):
    """Server-created session routing and channel authorization data."""

    session_id: str
    account_id: str
    scenario: str
    orchestration_mode: str
    expires_at: int
    voice_websocket_url: str
    ag_ui_agent_id: str
    capabilities: ChannelCapabilities


class ResetSessionResponse(ApiModel):
    """Receipt confirming that a commercial-card demo session was revoked."""

    session_id: str
    reset: bool = True


class VoiceLiveWarmupResponse(ApiModel):
    """Best-effort readiness result for an owner-bound Voice Live session."""

    session_id: str
    ready: bool


class AttachProjectionRequest(ApiModel):
    """Authorization and cursor for an attach-only retained projection."""

    capability: str = Field(min_length=1, max_length=4096)
    cursor: str | None = Field(default=None, max_length=128)


def _session_response(created) -> CreateSessionResponse:
    binding = created.binding
    query = urlencode(
        {
            "session_id": binding.session_id,
            "scenario": binding.scenario,
            "streaming_mode": (
                "voice_live"
                if binding.orchestration_mode == OrchestrationMode.VOICE_LIVE.value
                else "realtime"
            ),
        }
    )
    return CreateSessionResponse(
        session_id=binding.session_id,
        account_id=binding.account_id,
        scenario=binding.scenario,
        orchestration_mode=binding.orchestration_mode,
        expires_at=binding.expires_at,
        voice_websocket_url=f"/api/v1/browser/conversation?{query}",
        ag_ui_agent_id="midmarket-cards",
        capabilities=ChannelCapabilities(
            voice=created.voice_capability,
            projection=created.projection_capability,
        ),
    )


def get_authenticated_principal(request: Request) -> Principal:
    """Resolve the owner only from the authenticated frontend proxy assertion."""
    verifier = getattr(request.app.state, "midmarket_cards_proxy_assertion_authority", None)
    if not isinstance(verifier, ProxyAssertionAuthority):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "dependency_unavailable", "message": "Authentication is unavailable"},
        )
    try:
        return verifier.verify(request.headers.get(ProxyAssertionAuthority.HEADER_NAME))
    except SessionAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "authentication_required", "message": "Authentication is required"},
        ) from exc


def get_session_authority(request: Request) -> SessionAuthority:
    """Return the process-level authority initialized with the shared Redis client."""
    authority = getattr(request.app.state, "midmarket_cards_session_authority", None)
    if not isinstance(authority, SessionAuthority):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "dependency_unavailable",
                "message": "Session service is unavailable",
            },
        )
    return authority


def get_projection_store(request: Request) -> RedisProjectionStore:
    """Return the process-level retained projection store."""
    store = getattr(request.app.state, "midmarket_cards_projection_store", None)
    if not isinstance(store, RedisProjectionStore):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "dependency_unavailable",
                "message": "Projection service is unavailable",
            },
        )
    return store


def get_fee_credit_store(request: Request) -> RedisFeeCreditStore:
    """Return the session-owned synthetic fee credit store."""
    store = getattr(request.app.state, "midmarket_cards_fee_credit_store", None)
    if not isinstance(store, RedisFeeCreditStore):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "dependency_unavailable",
                "message": "Fee credit service is unavailable",
            },
        )
    return store


def get_demo_company_catalog(request: Request) -> DemoCompanyCatalog:
    """Return the process-level validated synthetic selector catalog."""
    catalog = getattr(request.app.state, "midmarket_cards_demo_catalog", None)
    if not isinstance(catalog, DemoCompanyCatalog):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "dependency_unavailable",
                "message": "Demo company catalog is unavailable",
            },
        )
    return catalog


PrincipalDependency = Annotated[Principal, Depends(get_authenticated_principal)]
AuthorityDependency = Annotated[SessionAuthority, Depends(get_session_authority)]
ProjectionStoreDependency = Annotated[RedisProjectionStore, Depends(get_projection_store)]
FeeCreditStoreDependency = Annotated[RedisFeeCreditStore, Depends(get_fee_credit_store)]
DemoCatalogDependency = Annotated[DemoCompanyCatalog, Depends(get_demo_company_catalog)]


def require_midmarket_cards_exposed() -> None:
    """Block new sessions when the refreshable exposure flag is disabled."""
    if not is_midmarket_cards_exposed():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "resource_not_found", "message": "Use case is unavailable"},
        )


@router.post(
    "/sessions",
    response_model=CreateSessionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Mid-Market Cards"],
)
async def create_session(
    body: CreateSessionRequest,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    demo_catalog: DemoCatalogDependency,
    _exposed: Annotated[None, Depends(require_midmarket_cards_exposed)],
) -> CreateSessionResponse:
    """Create a server-owned session bound to the authenticated principal and account."""
    try:
        demo_catalog.resolve(body.account_id)
        created = await authority.create_session(
            principal,
            account_id=body.account_id,
            orchestration_mode=body.orchestration_mode,
        )
    except (SessionAuthorizationError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "validation_failed", "message": "Session request is invalid"},
        ) from exc

    logger.info(
        "Midmarket cards demo session initialized mode=%s projection_ready=true",
        body.orchestration_mode.value,
    )
    return _session_response(created)


@router.post(
    "/sessions/{session_id}/capabilities",
    response_model=CreateSessionResponse,
    tags=["Mid-Market Cards"],
)
async def refresh_session_capabilities(
    session_id: str,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
) -> CreateSessionResponse:
    """Refresh browser channel capabilities for one active owner-bound session."""
    try:
        created = await authority.refresh_capabilities(session_id, principal=principal)
    except SessionAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "resource_not_found", "message": "Session is unavailable"},
        ) from exc
    return _session_response(created)


@router.post(
    "/sessions/{session_id}/voice-live/warmup",
    response_model=VoiceLiveWarmupResponse,
    tags=["Mid-Market Cards"],
)
async def warm_voice_live_session(
    session_id: str,
    request: Request,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
) -> VoiceLiveWarmupResponse:
    """Silently prepare the configured realtime model before an outbound call."""
    try:
        binding = await authority.authorize_session(session_id, principal=principal)
    except SessionAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "resource_not_found", "message": "Session is unavailable"},
        ) from exc
    if binding.orchestration_mode != OrchestrationMode.VOICE_LIVE.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "invalid_session_mode",
                "message": "Voice Live warmup requires a Voice Live session",
            },
        )

    from apps.artagent.backend.voice.voicelive.handler import (
        prepare_voicelive_session_warmup,
    )

    ready = await prepare_voicelive_session_warmup(
        request.app.state,
        session_id=binding.session_id,
        scenario_name=binding.scenario,
    )
    return VoiceLiveWarmupResponse(session_id=binding.session_id, ready=ready)


@router.delete(
    "/sessions/{session_id}",
    response_model=ResetSessionResponse,
    tags=["Mid-Market Cards"],
)
async def reset_session(
    session_id: str,
    request: Request,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    projection: ProjectionStoreDependency,
    fee_credits: FeeCreditStoreDependency,
) -> ResetSessionResponse:
    """Clear retained conversation events and revoke one owned demo session."""
    try:
        binding = await authority.end_session(session_id, principal=principal)
        await projection.clear(binding)
        await fee_credits.clear(
            tenant_id=binding.tenant_id,
            subject_id=binding.subject,
            session_id=binding.session_id,
            account_id=binding.account_id,
        )
    except SessionAuthorizationError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "resource_not_found", "message": "Session is unavailable"},
        ) from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "dependency_unavailable", "message": "Session reset is unavailable"},
        ) from exc
    from apps.artagent.backend.voice.voicelive.handler import (
        discard_voicelive_session_warmup,
    )

    await discard_voicelive_session_warmup(request.app.state, session_id=session_id)
    logger.info("Midmarket cards demo session reset completed")
    return ResetSessionResponse(session_id=session_id)


async def stream_projection_events(
    request: Request,
    *,
    store: RedisProjectionStore,
    binding,
    cursor: str | None,
    heartbeat_seconds: float = _PROJECTION_HEARTBEAT_SECONDS,
) -> AsyncIterator[str]:
    """Yield retained and live projection events without invoking model or tool work."""
    active_cursor = cursor
    while not await request.is_disconnected():
        replay = await store.replay(
            binding,
            cursor=active_cursor,
            limit=100,
            block_ms=max(1, int(heartbeat_seconds * 1000)),
        )
        if replay.gap:
            logger.info("Midmarket cards projection snapshot requested")
            active_cursor = replay.cursor
            yield _sse_event(
                "projection_snapshot_required",
                {"sessionId": binding.session_id, "cursor": active_cursor},
            )
            continue
        if replay.events:
            logger.info(
                "Midmarket cards projection replay delivered event_count=%d",
                len(replay.events),
            )
            for retained in replay.events:
                active_cursor = retained.cursor
                yield _sse_event("projection_event", retained.event.client_value(), retained.cursor)
            continue

        yield ": heartbeat\n\n"


def _sse_event(event: str, data: dict, event_id: str | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {json.dumps(data, separators=(',', ':'), sort_keys=True)}")
    return "\n".join(lines) + "\n\n"


@router.post(
    "/ag-ui/attach",
    response_class=StreamingResponse,
    tags=["Mid-Market Cards"],
)
async def attach_projection(
    body: AttachProjectionRequest,
    request: Request,
    principal: PrincipalDependency,
    authority: AuthorityDependency,
    store: ProjectionStoreDependency,
) -> StreamingResponse:
    """Attach to an existing session projection; this route never starts model work."""
    try:
        logger.info(
            "Midmarket cards projection attach requested reconnect=%s origin_present=%s",
            body.cursor is not None,
            request.headers.get("origin") is not None,
        )
        binding = await authority.authorize(
            body.capability,
            channel=SessionChannel.PROJECTION,
            origin=request.headers.get("origin"),
            principal=principal,
        )
        await store.replay(binding, cursor=body.cursor, limit=1)
    except (SessionAuthorizationError, ProjectionCursorError) as exc:
        logger.warning("Midmarket cards projection attach rejected")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "resource_not_found", "message": "Session is unavailable"},
        ) from exc

    logger.info("Midmarket cards projection attach authorized stream_ready=true")
    try:
        get_projection_metrics().record_attach(reconnect=body.cursor is not None)
    except Exception:
        pass

    return StreamingResponse(
        stream_projection_events(
            request,
            store=store,
            binding=binding,
            cursor=body.cursor,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
        },
    )
