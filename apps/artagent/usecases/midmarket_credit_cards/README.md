# Mid-Market Commercial Cards POC

This isolated vertical demonstrates a customer-facing voice advisor for mid-market commercial
cards. Each demo session binds the operator-selected one of five hand-authored synthetic callers, loads the
account after the call begins, and displays grounded current-card transactions and fees. As the
caller discusses future needs, the demo refreshes deterministic, evidence-backed comparisons
across 20 fictional products. The only customer outcome is an explicit-consent, non-binding
follow-up referral.

This is not a card application, credit decision, underwriting system, approval, or product offer.
No real customer, company, account, or product data is included.

## Architecture

```mermaid
flowchart LR
  Browser[Silent React operator console] -->|Authenticated dial and hang-up| Proxy[Authenticated Express proxy]
  Proxy --> Calls[FastAPI call API]
  Calls --> ACS[Azure Communication Services]
  Phone[Phone speaker and microphone] <-->|Call audio| ACS
  ACS -->|Media WebSocket| Voice[Voice Live handler]
    Voice --> Agent[Shared Python voice orchestrator]
    Agent --> Mongo[(Cosmos DB Mongo vCore)]
    Agent --> Search[(Azure AI Search)]
    Agent --> Projection[(Redis retained projection)]
    Projection -->|attach-only SSE| Proxy
    Proxy --> Browser
    Browser -->|owner-bound REST| Api[Use-case REST API]
    Api --> Mongo
    Api --> Search
```

The backend owns the session ID and immutable tenant, subject, account, scenario, and orchestration
mode binding. The authenticated frontend proxy replaces EasyAuth headers with a 30-second signed
principal assertion. Phone audio uses the ACS media WebSocket only; the browser has no microphone,
audio playback, or voice WebSocket in the live operator flow. Retained SSE can replay display
events but cannot start a model, submit text, or execute a tool. CopilotKit execution routes are
intentionally absent under [ADR-002](planning/adr-002-projection-transport.md).

Complete resources belong to TanStack Query. Projection state contains only transcript/activity
events and versioned account, recommendation, or referral references. Browser storage contains
only an opaque session ID and orchestration-mode preference.

The local call simulator starts each recommendation refresh 400 ms after assistant speech begins
and enforces at least three seconds between refresh queries. Search text is built from validated
goals and spend-category signals; raw account transactions and transcript text remain outside the
product-only Search index.

## Data Boundary

Dataset `2.1.0` contains five synthetic customer/account profiles, 30 recent business
transactions, six assessed-fee examples, and 20 fictional product records.
Mongo stores synthetic account and referral records. Search stores fictional product catalog
documents and 3,072-dimension embeddings only. Account, company, session, transcript, consent,
recommendation-owner, and referral fields are prohibited from Search.

The `2.0.0` curated catalog contains 20 fictional products in
`midmarket-card-products-v2`. Product tier, payment type, rewards, welcome offers, APRs, fees,
grace periods, benefits, controls, integrations, and tradeoffs are stored as explicit Search
fields so recommendations and comparisons remain grounded in source terms rather than prose-only
inference.

See [DATA_DICTIONARY.md](DATA_DICTIONARY.md) for field ownership, persistence, and disclosure
rules. The source manifest records counts, hashes, and the statement: "Hand-authored synthetic POC
fixtures; no production or customer source data."

## Local Workflow

Prerequisites are Python 3.11, the repository virtual environment, Node 24, and npm 10.9.3. The
verified local path uses synthetic fixtures and does not require Azure or model credentials.

From the repository root, validate data and run deterministic policy/retrieval gates:

```powershell
.\.venv\Scripts\python.exe -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli `
  --environment development --dry-run
.\.venv\Scripts\python.exe -m tests.evaluation.cli validate `
  --root apps/artagent/usecases/midmarket_credit_cards/evaluations
.\.venv\Scripts\python.exe -m tests.evaluation.cli run `
  --root apps/artagent/usecases/midmarket_credit_cards/evaluations `
  --fail-on-policy
```

Run the focused backend contracts:

```powershell
.\.venv\Scripts\python.exe -m pytest `
  tests/test_midmarket_resource_api.py `
  tests/test_midmarket_session_api.py `
  tests/test_midmarket_session_security.py `
  tests/test_midmarket_websocket_security.py `
  tests/test_midmarket_projection.py `
  tests/test_midmarket_projection_lifecycle.py -q
```

Build and test the isolated frontend:

```powershell
Set-Location apps/artagent/usecases/midmarket_credit_cards/frontend
npm ci
npm run build
npm run test:e2e
```

If global Node is not version 24, the verified Windows command is:

```powershell
npx --yes --package node@24 --call "npm ci && npm run build && npm run test:e2e"
```

Fixture URLs are `?fixture=ready`, `?fixture=account-error`, `?fixture=search-error`, and
`?fixture=no-results`. The normal route requires EasyAuth plus a provisioned backend; it never
falls back to fixture data.

## Azure Workflow

The repository root is a dedicated azd project. Provision the resource graph, acquire an ACS phone
number, apply it, and deploy both services:

```powershell
azd env new commercial-cards-dev
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd env set AZURE_LOCATION eastus2
azd env set ACS_DATA_LOCATION "United States"
azd provision

azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"
azd provision
azd deploy
```

Use [DEPLOYMENT.md](DEPLOYMENT.md) for prerequisites, phone-number acquisition, managed Voice Live
configuration, validation, rollback, and cleanup. The POC identity mode is for controlled
demonstrations only and must not be treated as production authentication.

## Verification Evidence

The offline evaluation currently passes 11 policy scenarios and 44 retrieval judgments:

- recall at 3: `44/44`;
- MRR: `42.833333/44`;
- category accuracy: `43/44`;
- ranking prohibited-field counterfactual: passed.

These metrics validate deterministic fixtures, not deployed Azure Search or model behavior. Use
[EVALUATION_REPORT.md](EVALUATION_REPORT.md) to record the required environment, commit,
dataset/catalog/model versions, numerators/denominators, warm samples, cold starts, and security
evidence after deployment.

## Operator Guides

- [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md): travel, fleet, no-result, outage, referral, rollback, cleanup.
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md): synthetic data fields and storage boundaries.
- [DEPLOYMENT.md](DEPLOYMENT.md): hidden-first staged deployment.
- [OBSERVABILITY.md](OBSERVABILITY.md): metrics, KQL, privacy canaries, Mongo POC exception.
- [backend/api/README.md](backend/api/README.md): owner-bound REST and SSE routes.
- [contracts/README.md](contracts/README.md): Python/Zod and retained event contracts.
- [evaluations/README.md](evaluations/README.md): offline deterministic gates.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Normal route returns `401` | Confirm the frontend and backend share the capability signing key and `MIDMARKET_CARDS_POC_IDENTITY_ENABLED=true` is limited to this POC. |
| Session route returns `404` | Confirm `midmarket-cards/exposed` is enabled only after smoke and the selected account is in the synthetic allowlist. |
| Session route returns `503` | Verify Redis, Mongo, Search, embedding, and signing-key runtime initialization. |
| Call phone is disabled | Projection must reach `connected` and the phone must be valid E.164 format. |
| Phone call closes with policy violation | Start a new session and ensure no second ACS or browser voice connection owns the session lease. |
| Projection reconnects repeatedly | Check CSRF cookie/header, signed proxy assertion, Redis stream availability, and capability expiry. |
| Product panel is empty | Run seed verification; a no-result response must not invent catalog products. |
| Referral returns `409` | Consent is exact and one-use; retry only the original idempotency key and identical payload. |
| Frontend build rejects Node | Use Node 24; `package.json` intentionally rejects other major versions. |
