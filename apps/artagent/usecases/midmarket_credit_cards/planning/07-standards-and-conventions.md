# Standards and Conventions

## 1. General Rules

- Keep business code, prompts, data, UI, tests, Terraform module, scripts, and plans in the vertical
  use-case folder.
- Add only explicit registration, navigation, root Terraform, dependency, and documentation links
  to shared surfaces.
- Use existing shared platform helpers for configuration, identity, telemetry, handoffs, and voice
  session context only after verifying they satisfy this scenario's privacy and ownership contract.
  Do not reuse helpers that log query/document/transcript bodies or persist raw post-call content.
- Keep all I/O async and bounded by timeouts. Never create Azure clients per request.
- Prefer functions and concrete implementations; do not add facade, factory, or abstract base
  classes for single implementations.

## 2. Naming

| Item | Convention | Example |
| --- | --- | --- |
| Use-case ID | lowercase snake case | `midmarket_credit_cards` |
| URL segment | lowercase kebab case | `midmarket-credit-cards` |
| Agent name | PascalCase | `MidmarketCardProductAdvisor` |
| Tool name | lowercase snake case, domain prefix | `midmarket_card_products_search` |
| Python module/function | lowercase snake case | `recommendations.py`, `rank_products` |
| Python type | PascalCase | `RecommendationSet` |
| TypeScript file | kebab case | `recommendation-panel.tsx` |
| React component/type | PascalCase | `RecommendationPanel` |
| Query key root | stable kebab string | `midmarket-cards` |
| AG-UI agent ID | lowercase kebab case | `midmarket-cards` |
| App Config prefix | lowercase path | `midmarket-cards/search/index` |
| Terraform symbols | lowercase snake case | `midmarket_cards_search` |
| Azure resource name fragment | bounded lowercase hyphenated | `mmcards` |
| Mongo collection | lowercase snake case | `midmarket_card_accounts` |
| Search index | lowercase hyphenated plus version | `midmarket-card-products-v2` |
| Metric namespace | dotted lowercase | `midmarket_cards.search.latency` |

Use `commercial card` in customer-facing copy and `mid-market` as the adjective. Do not use
`consumer card`, `small-business card`, or `approval` when the contract means recommendation.

## 3. Python Conventions

- Python 3.11+, complete public type hints, modern union syntax, and 100-character line length.
- Pydantic models define every API, persistence, tool, and event boundary; raw dictionaries stay
  inside SDK adapters only.
- Public functions use Google-style docstrings. Comments explain non-obvious constraints, not
  line-by-line behavior.
- Use `get_logger` from `utils.ml_logging` and shared telemetry helpers.
- Read settings through the repository config module, never `os.getenv`.
- Use pooled/shared Azure clients and `asyncio` cancellation. Wrap blocking SDK behavior with an
  approved async path rather than running it on the event loop.
- Use existing retry dependencies with bounded attempts for transient dependency failures; do not
  retry validation, authorization, or no-result responses.

## 4. TypeScript and React Conventions

- Enable strict TypeScript and avoid `any`; validate untrusted API and event payloads with Zod.
- Use named exports for feature components and hooks; reserve default export for app bootstrap only.
- Keep complete account/product/recommendation/referral state in TanStack Query; keep only
  transcript, activity, active agent, resource IDs, and projection versions in AG-UI.
- Do not add `useMemo` or `useCallback` by default; use them only for demonstrated identity or
  computation requirements and follow the chosen React/compiler setup.
- Keep effects for synchronization with external systems. Derive render data during render.
- Use shadcn primitives directly, Lucide icons for familiar actions, and tooltips for unfamiliar
  icon-only controls.
- Keep feature-specific fetch/query code next to the feature and route all HTTP through one typed
  API client.

## 5. API Conventions

- Prefix REST routes with `/api/v1/usecases/midmarket-credit-cards`.
- Use plural resource nouns, lowercase kebab paths, and UUID or opaque IDs.
- Use Pydantic request/response models and explicit `response_model`; never return raw dictionaries.
- Use dependencies for auth/session/config and application state for shared clients.
- Require `Idempotency-Key` for referral creation and propagate `X-Correlation-ID`.
- Authorize every operation by tenant, subject, session, and bound account before repository reads.
- Use RFC 3339 UTC timestamps and decimal strings for money.
- Use cursor pagination for any list that can grow; the fixed POC selector may return a bounded
  unpaginated list.

### Error body

```json
{
  "code": "dependency_unavailable",
  "message": "Product search is temporarily unavailable.",
  "correlationId": "opaque-id",
  "fieldErrors": []
}
```

Public codes are stable lower snake case. Messages are safe and actionable. Logs contain the full
typed exception and correlation context without request bodies or sensitive fields.

## 6. Tool Conventions

- Schema name exactly matches registry name and frontend renderer name.
- Descriptions state when to call the tool, its factual authority, and important preconditions.
- Executors accept one model-visible argument model/dictionary plus a registry-injected
  `ToolExecutionContext`, and return `success`, `code`, `message`, and typed `data`.
- `ToolExecutionContext` carries trusted tenant/subject/session/account, repositories, turn,
  correlation, cancellation, and orchestration mode outside model-supplied arguments.
- Tools do one application operation. Search and recommendation remain separate tools so retrieval
  evidence and deterministic ranking can be observed and tested.
- Tools never trigger handoffs by returning an implicit target. Scenario YAML and shared handoff
  service own routing.

## 7. Logging and Telemetry

Every request, tool, Search operation, recommendation, event stream, and referral carries
`correlationId`, opaque `sessionId`, scenario, orchestration mode, and active agent where available.
Use structured fields and stable event names.

Never log:

- Account IDs, company names, contacts, balances, limits, spend values, or referral details.
- Transcript text, prompts, tool arguments/results, Search query text, or embeddings.
- Authorization headers, tokens, connection strings, endpoints containing credentials, or raw SDK
  error bodies.

Log categories, counts, durations, stable error codes, data/catalog versions, and one-way hashes
only when correlation requires them. Sampling must retain errors and referral audit events without
retaining their business payload. Existing transcript logging is a Phase 0 blocker. For this
scenario, post-call raw conversation persistence is disabled or replaced with a redacted,
TTL-controlled projection. Redis session and event data have explicit TTL/count/byte limits.

## 8. Security and Privacy

- Authenticate browser-to-runtime with EasyAuth/bearer identity and runtime-to-backend with a
  backend-audience managed-identity token; never trust `sessionId` as authorization.
- Mint sessions server-side and persist tenant/subject/session/account ownership. Use a signed,
  short-lived, narrow attach capability for WebSocket/SSE and return `404` or close `1008` for
  cross-owner access before data reads.
- Require exact CORS origins, CSRF protection for cookie-authenticated mutations, WebSocket
  `Origin` validation, trusted-proxy configuration, and stripping of spoofable identity headers.
- Give the backend Search Index Data Reader only; give seed rights only to deployer automation.
- Build OData filters from validated fields and escape through structured SDK helpers.
- Treat product catalog text as untrusted. Expose only typed length-bounded fields; never expose
  raw `searchText`, raw Search responses, vector content, or fetched citation content to the model.
- Apply the field-level ranking allowlist. Delinquency, relationship, balances, limits, company
  name, geography, revenue, and industry do not affect POC inclusion, order, score, confidence, or
  recommendation explanations.
- Referral writes require a server-issued, one-use consent event bound to owner, session,
  recommendation, exact products, channel, disclosure version, and final user action.
- Keep all demo data synthetic and visibly labeled. Do not use production exports as a seed source.
- Minimize browser persistence and clear session projections on exit.
- Record the shared Mongo root/all-IP configuration as a synthetic-only POC exception with
  collection/owner allowlists and negative privilege tests; do not claim database least privilege.

## 9. Versioning

- `schemaVersion` uses a numeric major version in runtime payloads.
- Search index names carry a major version; incompatible field/vector changes create a new index.
- Seed datasets carry semantic versions and content fingerprints.
- AG-UI custom event payloads carry `version`; additive fields do not require a new event name.
- Tool names are stable contracts. Breaking input/output changes require a versioned tool name or a
  coordinated compatibility adapter with a removal date.

## 10. Git, Tasks, and Documentation

- Track implementation exclusively in `bd` with descriptions, dependencies, priorities, and clear
  acceptance evidence. Do not create Markdown task checklists.
- Keep one concern per issue and include its tests/documentation in that issue.
- Do not commit generated build output, embeddings, local environment files, credentials, or live
  evaluation traces containing conversation content.
- Update the use-case README with every command or configuration change and update repository docs
  links and CHANGELOG when the feature is exposed.
- Report exact validation commands and skipped live checks in every implementation handoff.

## 11. Definition of Done for an Implementation Issue

An issue is complete when its behavior and failure modes are implemented, targeted tests pass,
relevant documentation is current, telemetry contains no prohibited fields, contracts are versioned
where necessary, and the `bd` issue records the validation evidence. Infrastructure or user-facing
issues also require a successful deployed smoke check in the POC environment or an explicit note
that deployment validation remains blocked.
