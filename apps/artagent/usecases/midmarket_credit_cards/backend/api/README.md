# Mid-Market Cards REST API

The backend mounts this vertical at `/api/v1/usecases/midmarket-credit-cards`. All routes require
the short-lived assertion minted by the authenticated frontend proxy; raw EasyAuth headers on
direct backend ingress are rejected. Session-scoped routes authorize the immutable
tenant, subject, session, and account binding before any business repository read.

## Resources

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/demo-companies` | Return bounded synthetic selectors without source owner or account data. |
| `POST` | `/sessions` | Mint a server-owned session and short-lived voice/projection capabilities for an allowlisted selector. |
| `POST` | `/sessions/{sessionId}/capabilities` | Reauthorize an owned session and rotate independent channel capabilities without starting model/tool work. |
| `GET` | `/sessions/{sessionId}` | Rehydrate bounded display-safe projection events without model or tool execution. |
| `GET` | `/sessions/{sessionId}/account-summary` | Return an owner-safe synthetic account projection. |
| `GET` | `/products/{productId}?sessionId=...` | Return current fictional product details after session authorization. |
| `GET` | `/recommendations/{recommendationId}?sessionId=...` | Return an owner-safe retained recommendation. |
| `POST` | `/consent-events` | Issue 15-minute UI consent bound to one recommendation and exact product set. |
| `POST` | `/referrals` | Create an idempotent, non-binding referral after consuming exact consent once. |
| `GET` | `/referrals/{referralId}?sessionId=...` | Rehydrate a safe owner-bound referral receipt after refresh. |
| `POST` | `/ag-ui/attach` | Attach to retained SSE projection; never starts model work. |

`POST /referrals` requires `Idempotency-Key`. Retrying the same key and payload returns the
original referral. Reusing a key with a changed payload, stale consent, mismatched consent, or a
second idempotency key after consent consumption returns `409`.

## Errors And Correlation

Responses use the stable body below and echo a valid caller `X-Correlation-ID` or mint an opaque
replacement. Cross-owner and absent resources both return `404`; responses never include exception
strings, Search payloads, Cosmos keys, or synthetic source owner IDs.

```json
{
  "code": "resource_not_found",
  "message": "Resource is unavailable",
  "correlationId": "opaque-id",
  "fieldErrors": []
}
```

## Runtime Ownership

Registered deployments create one process-level Entra-only MongoDB, Azure AI Search, and Azure
OpenAI embedding client set. The repositories are shared by REST and the existing voice
orchestrator through server-owned execution context and are closed by application lifecycle
shutdown. No request creates a cloud client, and there is no native Mongo or Search-key fallback.

Required live settings are loaded through the central backend configuration: the OIDC-only Cosmos
Mongo URI and database name, HTTPS Search and Azure OpenAI endpoints, fixed product index and
collection names, and an embedding deployment. Disabled deployments do not import Azure Identity
or initialize these clients.