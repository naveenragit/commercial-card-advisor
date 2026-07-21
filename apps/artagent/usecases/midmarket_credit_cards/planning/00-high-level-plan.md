# Mid-Market Commercial Cards POC: High-Level Plan

## 1. Purpose

Build a customer-facing voice scenario for fictional mid-market commercial-card customers. The
voice agent will retrieve a synthetic company and card-account profile, answer account questions,
identify needs from the conversation, search a fictional commercial-card catalog in Azure AI
Search, and recommend the best matching products with evidence and a non-binding referral.

This is a proof of concept. It must demonstrate grounded recommendations and a coherent user
experience without implementing underwriting, approval, application submission, or production
network isolation.

## 2. Confirmed Decisions

| Decision | Selected approach |
| --- | --- |
| User experience | The AI is the customer-facing representative |
| Market | Commercial cards for mid-market businesses |
| Account data | Synthetic company and card-account records in a dedicated Cosmos collection |
| Product data | Fictional products in Azure AI Search |
| Search isolation | One new low-cost Search service with `midmarket-card-products-v2` |
| Recommendation outcome | Explain, compare, and create a non-binding referral only |
| Frontend | Separate React 18 + Vite + TypeScript SPA |
| UI libraries | shadcn/ui, Tailwind CSS, TanStack Query, TanStack Table, CopilotKit v2 |
| Streaming | Existing WebSocket for audio and text plus an attach-only AG-UI SSE projection |
| Shared platform | Reuse FastAPI, voice orchestrators, agent framework, Cosmos, Redis, Foundry, telemetry, and App Configuration |

## 3. Architectural Direction

All use-case-owned source, data, infrastructure module code, frontend code, tests, and plans will
live under `apps/artagent/usecases/midmarket_credit_cards/`. For this POC, one explicit Python
registration module will add the use case to the existing agent, scenario, tool, API, and
evaluation surfaces before FastAPI router assembly. A generalized manifest/plugin framework is
deferred until a second vertical demonstrates the need.

The existing loaders currently scan fixed registry directories and the API mounts routers
statically. The implementation must add configurable roots and one explicit use-case registration
index rather than copy prompts and executors into several shared folders. Shared registries remain
authoritative; startup fails on duplicate or malformed enabled registrations.

```mermaid
flowchart LR
    Customer[Customer voice] --> VoiceWS[Existing voice WebSocket]
    VoiceWS --> Orchestrator[Shared voice orchestrator]
    Orchestrator --> Representative[MidmarketCardRepresentative]
    Representative --> AccountTool[midmarket_account_profile_get]
    Representative --> Advisor[MidmarketCardProductAdvisor]
    Advisor --> SearchTool[midmarket_card_products_search]
    Advisor --> RankTool[midmarket_card_recommendations_create]
    AccountTool --> Cosmos[(Shared Cosmos DB\nuse-case collections)]
    SearchTool --> Search[(Azure AI Search\nmidmarket-card-products-v2)]
    RankTool --> Search
    Orchestrator --> EventBridge[AG-UI event bridge]
    EventBridge -->|SSE| CopilotRuntime[CopilotKit runtime]
    CopilotRuntime --> WebApp[React 18 use-case SPA]
    WebApp -->|audio and text| VoiceWS
    WebApp -->|server state| Api[Use-case REST API]
    Api --> Cosmos
```

### Transport rule

There will be at most one active Python orchestrator/model connection for a session. Audio and
customer text stay on the existing WebSocket path. CopilotKit may attach to an AG-UI SSE projection
of that active run; it must not start an orchestrator, submit model input, or execute a tool. A
time-boxed integration spike will prove the exact `/info`, `/run`, `/connect`, and `/stop` semantics
before feature integration proceeds.

Closing or refreshing the browser closes the current voice WebSocket and therefore the live model
connection. Reconnection rehydrates a new orchestrator instance from persisted safe session state;
it is not represented as preservation of the original live run. The AG-UI projection may replay
events without re-executing them.

## 4. Proposed Vertical Folder

```text
apps/artagent/usecases/midmarket_credit_cards/
|-- registration.py
|-- backend/
|   |-- agents/
|   |-- api/
|   |-- application/
|   |-- domain/
|   |-- infrastructure/
|   |-- scenario/
|   `-- tools/
|-- data/
|   |-- accounts/
|   |-- products/
|   `-- schemas/
|-- frontend/
|   |-- server/
|   `-- src/
|-- infra/
|   `-- terraform/
|-- scripts/
|-- tests/
|   |-- evaluation/
|   |-- integration/
|   `-- unit/
`-- planning/
```

The implementation may add thin shared integration files where required, but business logic,
prompts, schemas, seed data, and UI components must remain in this folder.

## 5. Core Capabilities

### Account service

- Retrieve a synthetic company profile by `account_id` after demo identity selection.
- Return company size, industry, annual revenue band, employee/cardholder counts, current cards,
  limits, utilization, delinquency status, spend mix, travel patterns, and requested controls.
- Exclude full account numbers, tax identifiers, and personal data from logs and Search queries.

### Product search

- Store only product catalog content in Azure AI Search; never index customer account data.
- Use hybrid keyword and vector retrieval with metadata filters for active products and commercial
  segment applicability.
- Use the shared Foundry embedding deployment and cosine similarity with a versioned index schema.
- Return source fields and search evidence needed to explain each match.

### Recommendation service

- Apply product-active and requested-capability applicability rules before ranking; do not infer
  credit eligibility.
- Combine normalized search relevance with deterministic profile, spend, capability, and cost-fit
  scores using configuration-owned weights.
- Return the top three products with score breakdowns, evidence, tradeoffs, and missing-data flags.
- Never describe a recommendation as approval, pre-approval, guaranteed savings, or underwriting.
- Create a referral record only after explicit customer consent.

### Agent scenario

- `MidmarketCardRepresentative` starts the call, retrieves account context, and handles account
  questions.
- `MidmarketCardProductAdvisor` performs grounded search, comparison, recommendation, and referral.
- Reuse shared fraud and human-escalation capabilities where they fit the scenario.
- Preserve context during discrete handoff between representative and advisor.

### User interface

- Add a Mid-Market Cards navigation item to the existing UI that opens the isolated SPA.
- Provide a work-focused call workspace: voice controls, transcript, company/account summary,
  current cards, live recommendation state, product comparison, and referral confirmation.
- Use TanStack Query for REST server state and TanStack Table for current-card and product tables.
- Use CopilotKit AG-UI state and tool rendering for transcript/activity plus recommendation
  resource ID/version events; TanStack Query owns complete resources.

## 6. Infrastructure Scope

Use existing resource group, managed identities, Cosmos, Foundry, Redis, App Configuration,
Container Apps environment, registry, and monitoring. Add only:

- One Basic Azure AI Search service for the POC.
- Search RBAC for backend query access and deployment/seed access.
- One Search index and idempotent seed process.
- Dedicated Cosmos collections and idempotent synthetic account seeding.
- One Container App for the React SPA and CopilotKit runtime server.
- Namespaced App Configuration keys and deployment outputs.

The use-case Terraform module will be invoked by the active root Terraform configuration; it will
not define its own provider or state backend.

## 7. Delivery Phases

| Phase | Outcome | Exit criterion |
| --- | --- | --- |
| 0. Security, contracts, and spike | Principal-bound session, privacy prerequisites, contracts, exact AG-UI bridge proof | One active voice orchestrator is projected through CopilotKit without a second model executor |
| 1. Data and infrastructure | Search service/index, Cosmos collections, seed data | Idempotent seed and query smoke tests pass |
| 2. Domain and tools | Account retrieval, search, ranking, referral services | Unit and integration contracts pass with deterministic recommendations |
| 3. Voice scenario | Agents, prompts, tools, handoffs, guardrails | Scripted calls complete account and recommendation journeys |
| 4. Frontend | React 18 workspace and existing-app navigation | Desktop/mobile Playwright flows and nonblank screenshots pass |
| 5. Evaluation and hardening | Adversarial, grounding, latency, failure-mode coverage | POC acceptance suite meets documented thresholds |

## 8. POC Acceptance Criteria

- A demo user can select one of at least five synthetic companies and start a call.
- The agent retrieves the selected account and accurately answers supported account questions.
- The product catalog contains at least eight fictional commercial-card products across travel,
  purchasing, fleet, virtual-card, cashback, and working-capital needs.
- Each recommendation is grounded in Search results and includes at least two account or
  conversation-specific fit reasons plus one tradeoff.
- The top-three recommendation result is deterministic for fixed account and conversation input.
- No raw customer identifiers or account details are written to AI Search or application logs.
- Search outage, no-result, missing-account, stale-product, and SSE reconnect states are visible
  and recoverable.
- The backend mints the session ID, binds it to an authenticated principal and one synthetic
  account, and denies cross-principal access on REST, WebSocket, SSE replay, recommendations, and
  referrals.
- Browser refresh is documented and tested as safe state reconstruction with a new voice model
  connection; event replay never repeats a tool execution or referral write.
- The use case works with both supported voice orchestration modes unless the Phase 0 spike records
  and approves a narrower POC limitation.
- Existing banking and insurance scenarios continue to pass their contract tests.

## 9. Out of Scope

- Credit decisions, underwriting, or binding eligibility.
- Card application submission, e-signature, fulfillment, or account changes.
- Real customer or bank product data.
- Production private networking, disaster recovery, or multi-region deployment.
- Replacing the existing React 19/MUI application.
- Storing account data or conversation transcripts in Azure AI Search.

## 10. Detailed Plans

The following sub-plans define the implementation contracts:

1. `01-architecture-and-boundaries.md`
2. `02-domain-data-and-search.md`
3. `03-backend-agents-and-api.md`
4. `04-frontend-and-streaming.md`
5. `05-infrastructure-and-deployment.md`
6. `06-testing-evaluation-and-rollout.md`
7. `07-standards-and-conventions.md`
8. `08-adversarial-review-disposition.md`

Implementation work is tracked under Beads epic `art-d0s`. The compatible repository tracker
export is stored in `.beads/issues.jsonl`; Markdown checklists are not used for task tracking.

## 11. Research Basis

- Azure AI Search recommends hybrid text and vector queries, with `Search Index Data Reader` for
  query access and contributor roles for index management.
- Azure AI Search requires a billable tier such as Basic for role-based access.
- CopilotKit v2 uses AG-UI events over SSE for messages, tool calls, state snapshots/deltas, and
  lifecycle events. Its runtime exposes discovery and agent run/connect routes under a base path.
- shadcn/ui supports a Vite + TypeScript + Tailwind setup; TanStack Query owns remote server state
  and TanStack Table supplies headless table behavior.

References:

- <https://learn.microsoft.com/azure/search/search-how-to-create-search-index>
- <https://learn.microsoft.com/azure/search/hybrid-search-how-to-query>
- <https://docs.copilotkit.ai/concepts/architecture>
- <https://docs.copilotkit.ai/backend/runtime-endpoints>
- <https://ui.shadcn.com/docs/installation/vite>
