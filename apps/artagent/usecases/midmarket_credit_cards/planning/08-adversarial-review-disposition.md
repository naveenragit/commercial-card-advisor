# Adversarial Review Disposition

## 1. Review Outcome

Four independent reviews challenged architecture/runtime ownership, security/privacy, frontend and
AG-UI integration, and delivery/testability. The first draft is superseded by plans `00` through
`07` as revised with this disposition.

Phase 0 remains a no-go until the session, transport, replay, privacy, route, and package contracts
below pass executable checks. No commercial-card feature implementation should integrate with the
live voice path before that gate. Domain contracts, explicit registration, fixture-driven UI, and
infrastructure preflight may proceed in parallel.

## 2. Accepted Findings and Decisions

| Review finding | Disposition | Owning Beads issue |
| --- | --- | --- |
| Browser refresh cannot preserve the current live Python/model run | Accepted. Refresh ends the current voice connection; explicit reconnect creates a new `agentInstanceId` and reconstructs safe state. Projection replay never re-executes work. | `art-d0s.1`, `art-d0s.15` |
| Stock AG-UI `HttpAgent` is active rather than a passive mirror | Accepted. Phase 0 must prove an attach-only custom runner and exact route semantics. Failure selects the custom authenticated WebSocket/SSE UI fallback without CopilotRuntime. | `art-d0s.1`, `art-d0s.7`, `art-d0s.15` |
| Session correlation was mistaken for authorization | Accepted. FastAPI mints sessions and binds tenant, subject, account, scenario, and mode. All channels authorize that tuple using narrow attach capabilities plus server identity. | `art-d0s.1`, `art-d0s.8` |
| Tools had no trusted execution-context path | Accepted. Add non-model-visible `ToolExecutionContext` propagation through both orchestrators and the registry. | `art-d0s.1`, `art-d0s.9` |
| General manifest discovery was understated | Accepted. Use one explicit POC registration module before router assembly; defer generalized plugins until a second vertical. | `art-d0s.2` |
| Redis pub/sub cannot provide replay or cross-replica correctness | Accepted. Use bounded Redis Streams, monotonic sequences, explicit cursors, gap snapshots, and persist-before-fan-out. | `art-d0s.7` |
| VoiceLive and SpeechCascade handoff/event behavior may differ | Accepted. Normalize precedence and execute cross-mode contracts; record an approved POC limitation if parity is infeasible. | `art-d0s.1`, `art-d0s.9` |
| Consent boolean was not evidence of customer consent | Accepted. Require a server-issued, short-lived, one-use event bound to owner, session, recommendation, exact products, channel, and disclosure version. | `art-d0s.3`, `art-d0s.6`, `art-d0s.8` |
| Existing logs/post-call persistence violate the privacy promise | Accepted as a Phase 0 blocker. Redact or disable content logging and raw post-call persistence for this scenario; scan all sinks with unique canaries. | `art-d0s.1`, `art-d0s.11`, `art-d0s.16` |
| Account fields could drive underwriting-like steering | Accepted. Ranking has a field-level allowlist and prohibited-field counterfactual tests. Revenue and industry are descriptive only in the POC. | `art-d0s.3`, `art-d0s.6`, `art-d0s.12` |
| Retrieved catalog content can inject instructions | Accepted. Expose typed, bounded fields only; exclude raw `searchText`, Search responses, vectors, and fetched citation content. | `art-d0s.3`, `art-d0s.6`, `art-d0s.9` |
| Query and AG-UI both owned complete recommendation state | Accepted. TanStack Query exclusively owns full resources; projection events carry activity, IDs, and monotonic versions. | `art-d0s.10`, `art-d0s.15` |
| Node/package/runtime assumptions were not reproducible | Accepted. Use Node 24 LTS and exact package/import pins with a committed lockfile and compile proof. | `art-d0s.1`, `art-d0s.10` |
| Search schema and lifecycle were overbuilt or incomplete | Accepted. Define the complete vector profile and use one physical POC index; defer aliases, cache, automatic rollover, and prune. | `art-d0s.3`, `art-d0s.5` |
| Smoke checks ran before service deployment | Accepted. Separate preflight, provision, seed verification, deploy, authenticated postdeploy smoke, and exposure. | `art-d0s.4`, `art-d0s.5`, `art-d0s.13` |
| Registration and exposure flags were conflated | Accepted. Register packaged code at startup and gate navigation/new sessions with refreshable `MIDMARKET_CARDS_EXPOSED`. | `art-d0s.2`, `art-d0s.13` |
| Evaluation command was commented out and thresholds lacked denominators | Accepted. Add an active failing CLI/test path, ordered events/claim support, labeled retrieval metrics, and explicit samples/warmups. | `art-d0s.12`, `art-d0s.16` |
| Beads graph was over-serialized and missed deployment dependencies | Accepted. Domain, registration, infrastructure, and fixture UI can proceed in parallel; live integration and deployed gates are separate; deployment depends on agents/scenario. | Beads graph |

## 3. Explicit POC Exceptions and Residual Risks

### CopilotKit transport

CopilotKit is conditional, not an architectural requirement. Phase 0 must prove a passive,
authorized, reconnectable projection without a second executor. The approved fallback keeps audio
and text on the existing WebSocket and renders versioned WebSocket or dedicated SSE events with
React and TanStack Query.

### Mongo privilege and network boundary

The shared Cosmos DB for MongoDB vCore deployment currently grants broad root privileges to the
backend identity and permits broad public firewall access. This is an explicit synthetic-only POC
exception. Collection and owner allowlists, unavailable native credentials, monitoring, and
negative deployed tests are compensating controls, not least privilege. Real data or production use
is blocked until the role/network boundary is narrowed or a dedicated cluster is used.

### Cross-mode parity

Both voice modes remain the target. Phase 0 may approve one mode for the POC only when the failed
contract is documented, the UI hides the unsupported mode, and no plan or demo claims parity.

## 4. Decisions Preserved

- Isolated React 18 application and unchanged React 19/MUI bundle.
- Existing WebSocket as conversational owner and one active Python orchestrator per session.
- YAML agents, scenario-owned handoffs, central tool registry, and shared application services.
- Product-only Azure AI Search and owner-scoped Mongo account/referral collections.
- Hybrid retrieval followed by deterministic, explainable ranking with stable tie-breaking.
- Synthetic-only data, fictional products, non-binding recommendations, and consensual referrals.
- Search runtime reader-only RBAC and deployer-only data-plane mutation.
- Explicit VoiceLive/SpeechCascade validation, accessible UI, rollback, and cleanup evidence.

## 5. Implementation Gate

Phase 0 closes only with executable evidence for package compatibility, server-owned session
authorization, WebSocket/SSE/REST/CopilotKit channel security, route ownership, retained replay,
reconnect reconstruction, no duplicate model/tool execution, privacy canaries, and cross-mode
behavior. A prose-only ADR does not satisfy the gate except to record an approved transport fallback
or one-mode POC limitation after the failed proof is reproduced.
