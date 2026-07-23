# Architecture and Boundaries

## 1. Goals

- Keep use-case behavior independently understandable and removable.
- Reuse the shared voice, agent, state, identity, telemetry, and deployment platform.
- Preserve one agent run and one recommendation state per customer session.
- Add the fewest shared extension points necessary for vertical packaging.
- Support both browser voice orchestration modes without branching domain logic.

## 2. Ownership Boundaries

| Concern | Owner | Rule |
| --- | --- | --- |
| Audio transport and turn detection | Shared voice platform | No use-case-specific audio loop |
| Agent and scenario parsing | Shared registries | Add explicit POC search roots; keep `UnifiedAgent` and `ScenarioConfig` |
| Handoff routing | Scenario YAML | Never hard-code routing in an agent or tool |
| Commercial-card prompts and tools | Use-case package | Do not add behavior to the retail-card agent |
| Account and product schemas | Use-case domain | Version at API, seed, and event boundaries |
| Cosmos client lifecycle | Shared Cosmos infrastructure | No per-request clients and no direct client creation in tools |
| Search client lifecycle | Shared pool or application state | One async client per process/configuration, not per query |
| Product retrieval and ranking | Use-case application services | Retrieval and ranking stay separate and independently testable |
| Voice-to-UI event normalization | Use-case AG-UI bridge | Consume shared voice events; do not own LLM execution |
| CopilotKit runtime | Isolated frontend server | Authenticated attach/projection proxy only; no model or tools |
| UI server state | TanStack Query | Do not duplicate REST state in CopilotKit state |
| Live conversational state | AG-UI/CopilotKit | Key all state by the voice `sessionId` |

## 3. Use-Case Registration

Add `apps/artagent/usecases/midmarket_credit_cards/registration.py` and one shared registration
index imported before FastAPI router assembly. The module declares agent and scenario roots, the
tool registration module, API router, and evaluation scenario root. It contains no business
configuration and performs no network I/O.

Registration is deterministic and fail-fast when the packaged use case is enabled for startup.
Invalid paths, duplicate agent names, duplicate scenario names, duplicate API prefixes, and
duplicate tool names fail startup with a configuration error. The use case is registered whenever
it is packaged; a separate refreshable exposure flag controls new session creation and navigation.
A generalized manifest/plugin format is out of scope for this POC.

### Shared integration changes

| Existing surface | Planned change |
| --- | --- |
| `registries/agentstore/loader.py` | Accept explicit additional roots and merge with duplicate detection |
| `registries/scenariostore/loader.py` | Accept explicit scenario roots and expose a reset hook for tests |
| `registries/toolstore/registry.py` | Import the explicit use-case registration module after built-ins |
| `api/v1/router.py` | Include the use-case router before the FastAPI application is created |
| Application startup | Validate registration once and put resolved use-case config in application state |
| Existing frontend navigation | Add one Mid-Market Cards navigation destination; no component sharing is required |
| Active Terraform root | Invoke the use-case Terraform module and expose service configuration |

The implementation must not use symlinks, generated copies, path mutation, runtime file writes, or
lifespan-time router mutation to make the shared registries see use-case files.

## 4. Runtime Components

```mermaid
flowchart TB
    subgraph Browser
        UI[React 18 workspace]
        CK[CopilotKit hooks]
        Audio[Audio controls]
    end

    subgraph FrontendContainer[Use-case frontend Container App]
        Static[Vite assets]
        Runtime[Express CopilotKit runtime]
        Proxy[Same-origin API/WS proxy]
    end

    subgraph BackendContainer[Existing FastAPI Container App]
        BrowserEndpoint[Browser voice endpoint]
        Voice[VoiceLive BYOM gpt-realtime-2.1 or SpeechCascade gpt-4o]
        Broker[Session event broker]
        Agui[FastAPI AG-UI adapter]
        Api[Use-case REST API]
        Agents[Shared agent runtime]
        Domain[Use-case application services]
    end

    UI --> Static
    Audio --> Proxy --> BrowserEndpoint
    CK --> Runtime
    Runtime -->|custom attach runner| Agui
    BrowserEndpoint --> Voice --> Agents --> Domain
    Voice --> Broker --> Agui
    Api --> Domain
```

The frontend container gives the browser a same-origin surface. The server proxies API and
WebSocket requests to FastAPI, including HTTP upgrade handling, and mounts the pinned CopilotKit
runtime at `/api/copilotkit`. Phase 0 must prove whether a custom runner can expose agent id
`midmarket-cards` as an attach-only projection over the FastAPI adapter. It does not register a
model or server tools, and a stock `HttpAgent` is not assumed to be passive.

## 5. Session and Event Model

The authenticated backend creates an opaque UUID `sessionId`, binds it to tenant, subject, selected
synthetic account, scenario, and allowed orchestration mode, and returns short-lived attach
capabilities for browser channels. The same value is:

- Sent as `session_id` to the existing browser voice WebSocket.
- Used as the AG-UI `threadId`.
- Included in REST mutations and telemetry baggage.
- Stored on recommendation and referral records.

`threadId` identifies the call/session. `agentInstanceId` identifies the current Python
orchestrator/model connection. `turnId` identifies each customer input and is used for idempotency
and observability. The AG-UI projection uses one call-scoped lifecycle while attached; connection
and replay snapshots do not invent a second run lifecycle. The backend rejects simultaneous active
turns for one session with `409 session_turn_in_progress`.

Every REST, WebSocket, CopilotKit, AG-UI, replay, recommendation, and referral operation authorizes
the tenant/subject/session tuple; equality of `threadId` and `sessionId` is correlation only. The
browser-facing server validates EasyAuth/bearer identity, origin, and CSRF where cookies are used,
then exchanges it for a narrow, short-lived channel capability. Runtime-to-backend requests use a
separate managed-identity bearer token with the intended backend audience and carry the authorized
user/session claims. Spoofable identity headers and query parameters are stripped.

Reconnection uses the same `threadId`, an explicit event cursor, and a bounded Redis Stream. Event
payloads contain tenant/subject ownership metadata server-side and opaque IDs/display-safe
summaries client-side, never full account documents. On an expired or trimmed cursor, the backend
returns message and state snapshots before live events. Replayed events never execute a tool.

### Required AG-UI mapping

| Platform event | AG-UI event |
| --- | --- |
| Projection attached | One call-scoped `RUN_STARTED` plus initial message/state snapshots |
| Customer transcript final | user text message events |
| Agent text delta/final | assistant text message events |
| Tool request/arguments/result | tool-call start/args/end/result events |
| Account context loaded | RFC 6902 `STATE_DELTA` with account resource ID/version only |
| Recommendations updated | RFC 6902 `STATE_DELTA` with recommendation ID/version only |
| Referral created | RFC 6902 `STATE_DELTA` with referral ID/version only |
| Handoff | `CUSTOM` event named `agent_handoff` plus `activeAgent` state delta |
| Recoverable degradation | `CUSTOM` event named `service_degraded` |
| Projection/call ended | Exactly one `RUN_FINISHED` |
| Unhandled failure | `RUN_ERROR` with a stable public error code |

## 6. Phase 0 Integration Spike

The first implementation slice proves the riskiest boundary with fake domain data:

1. Pin an exact compatibility matrix for React, Node, CopilotKit, AG-UI, Express, and Zod.
2. Start the React 18 app and Express runtime with required authentication.
3. Discover `midmarket-cards` through CopilotKit `/info`.
4. Create a server-owned session and attach one voice WebSocket and one authorized projection.
5. Keep audio and text on the WebSocket; prove `/run` cannot start another Python orchestrator.
6. Stream one user transcript, one assistant response, one fake tool lifecycle, and one state delta.
7. Exercise connect-before-run, duplicate attach, stop, idle heartbeat, runtime/backend restart,
  cursor gap, and two backend replicas.
8. Refresh the browser, reconstruct a new voice model connection, and replay projections without
  repeating a tool or terminal event.
9. Verify cross-principal session, cursor, REST, WebSocket, and SSE requests fail before data reads.
10. Run the proof against VoiceLive and SpeechCascade and capture event-contract differences.

The spike fails if CopilotKit requires a second model-backed agent, if attach/connect/stop semantics
cannot be represented honestly, if replay re-executes work, or if the bridge adds unbounded
buffering. If it fails, remove CopilotKit from the production transport path: keep audio/text on the
authenticated WebSocket, publish versioned UI events through that socket or a dedicated SSE
endpoint, and render them with React plus TanStack Query. Do not silently ship dual conversations.

## 7. Concurrency and Failure Behavior

- The session event broker persists to a bounded Redis Stream before best-effort fan-out and
  disconnects slow consumers with a resumable cursor rather than blocking audio processing.
- Search and Cosmos calls use explicit timeouts and cancellation propagation.
- Search failure returns account service and comparison of already-retrieved products, but no new
  recommendation is invented.
- Cosmos account failure allows generic product education only and marks recommendations
  `profile_incomplete`.
- SSE failure does not end the voice call; the UI shows reconnecting and rehydrates from REST plus
  the event cursor.
- Voice disconnect cancels the active orchestrator/model connection, persists safe state, and ends
  that projection lifecycle. A later voice attach creates a new `agentInstanceId`.
- Referral writes use an idempotency key based on session and customer confirmation event.

## 8. Architecture Decisions to Record

Implementation should add short ADRs only for decisions that change during delivery:

- ADR-001: explicit vertical registration contract and criteria for later generalization.
- ADR-002: attach-only AG-UI projection or custom event-transport fallback.
- ADR-003: deterministic recommendation ranking after hybrid retrieval.
- ADR-004: Search contains product data only; Cosmos contains synthetic account data.

## 9. Completion Evidence

- Registration contract tests cover packaged, exposed, hidden, malformed, and duplicate assets.
- Existing registry and scenario tests pass unchanged.
- The Phase 0 transport test proves at most one active Python orchestrator per session in both modes
  and documents reconstruction after voice reconnect.
- Session correlation is visible in traces across WebSocket, SSE, tools, Search, and Cosmos.
- Removing the explicit use-case registration entry and root Terraform invocation removes the
  feature without edits to existing retail-card behavior.
