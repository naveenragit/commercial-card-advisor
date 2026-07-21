# Mid-Market Commercial Cards Frontend

This isolated workspace targets Node 24 LTS and npm 10.9.3. All package versions are exact and
the committed `package-lock.json` is the installation authority.

## Phase 0 Compatibility Matrix

| Surface | Exact version | Supported import |
| --- | --- | --- |
| Node | 24.18.0 proof; engine `>=24 <25` | Node ESM |
| npm | 10.9.3 | lockfile v3 |
| React / React DOM | 18.3.1 | `react`, `react-dom/client` |
| TypeScript | 5.9.3 | strict project references |
| Vite / React plugin | 7.3.5 / 5.1.4 | `vite`, `@vitejs/plugin-react` |
| Express | 5.2.1 | `express` |
| Zod | 4.4.3 | `zod` |
| TanStack Query / Table | 5.90.21 / 8.21.3 | Query-owned REST resources, headless tables |
| Tailwind / Vite plugin | 4.1.18 / 4.1.18 | `tailwindcss`, `@tailwindcss/vite` |
| Radix Dialog | 1.1.15 | accessible comparison and consent dialogs |
| Lucide React | 0.468.0 | familiar control icons |
| Vitest / Playwright | 4.1.9 / 1.58.2 | component and compiled-server browser tests |
| axe-core | 4.11.0 | component and browser accessibility checks |
| CopilotKit runtime | Not installed | Rejected by ADR-002 |
| AG-UI client runtime | Not installed | Retained SSE events render directly |

ADR-002 selected the authenticated existing voice WebSocket plus owner-bound retained SSE
projection. This server does not expose CopilotKit `/info`, `/run`, `/connect`, or `/stop` routes
and cannot create a model or execute a tool.

## Authenticated Workspace

The normal route is the authenticated responsive commercial-card call workspace. The operator
selects one bounded synthetic account before creating its owner-bound backend session. The UI
attaches retained SSE and enables explicit voice connection only after projection is ready. It
keeps account balances and activity hidden until the phone call connects and the account resource
is projected, simulating a phone-number match. **Reset demo** ends an accepted active call, releases
the projection, deletes its retained conversation events, revokes the backend session, and clears
the session-owned synthetic fee credit plus the browser-owned conversation, referral, phone, and
cached resource state before returning to the account selector. A real phone call uses the deployed
Azure workspace; `npm run demo:local` intentionally exercises the same browser contracts without
placing a call. Audio uses bounded 24 kHz PCM16 and
customer text uses the same sole browser-conversation WebSocket. Refresh reconstructs safe state
and rotates channel capabilities without silently starting voice.

Express validates EasyAuth, exact Origin, and double-submit CSRF; strips cookies, bearer tokens,
platform identity headers, and browser-supplied proxy assertions; then mints a 30-second signed
principal assertion for FastAPI. Only `/ws/backend/api/v1/browser/conversation` may upgrade.

## Navigation and detail pages

A persistent left navigation rail (react-router `HashRouter`) wraps the workspace with two primary
links — **Live call** (`#/`) and **Architecture** (`#/architecture`). The Architecture page renders
the same high-level system diagram as `docs/architecture-overview.html`, ported to a themed React
view using the shared `--cp-*` tokens. Two detail routes show full records: **account details**
(`#/account`) and **product details** (`#/product/:productId`); each has a **Back to call** button
that returns to the transcript view. The live call/projection is never torn down during navigation —
the workspace stays mounted (hidden) so the WebSocket survives.

The account-lookup tool bubble links to the account details page, and each product listed in the
product-search bubble links to its product details page. Product ids are derived on the client by
slugifying the displayed product name (`name.toLowerCase().replace(/[^a-z0-9]+/g, "_")`), which
matches every seeded catalog id. Detail pages read the opaque session id from session storage and
fetch complete records through the Query-owned `account-summary` and `products/{id}` resources.

## Fixture Workspace

Fixture mode includes the
synthetic account snapshot, projection-driven transcript and activity, Query-owned product and
recommendation resources, current-card and comparison tables, scoped degradation states, exact
consent confirmation, and a Query-owned referral receipt. It does not open a voice WebSocket or
projection stream.

TanStack Query is the sole owner of complete account, product, recommendation, and referral
resources. Projection helpers keep messages, activity, resource IDs, and monotonic versions only.
A stale resource version cannot replace a newer observed projection. Session storage is limited to
the opaque session ID and orchestration-mode preference; transcript and resource payloads are not
persisted.

Fixture query values are available for local and browser checks:

- `?fixture=ready`
- `?fixture=account-error`
- `?fixture=search-error`
- `?fixture=no-results`

The Node 24.18.0 production proof compiles the strict TypeScript client and Express server, then
starts `dist-server/index.js`. Runtime probes return `200 {"status":"ok"}` from `/healthz`, retain
`404` for unknown `/api/*` paths, and serve the SPA only for browser navigation. `npm audit
--audit-level=high` passes. The remaining low-severity advisory affects esbuild only while running
Vite's Windows development server; the deployed process serves precompiled assets through Express.

## Commands

Run with Node 24:

```powershell
npm ci
npm run build
npm run test:e2e
npm start
```

On a machine whose global Node is older, the verified Windows ARM64 proof command is:

```powershell
npx --yes --package node@24 --call "npm ci && npm run build && npm run test:e2e"
```

`npm start` requires `BACKEND_ORIGIN`, `FRONTEND_ORIGIN`,
`MIDMARKET_CARDS_CAPABILITY_SIGNING_KEY`, and `PORT`. The signing key is supplied through the
frontend Container App's Key Vault-backed secret; never place it in browser code.

The existing React 19 host discovers exposed verticals from `/api/v1/usecases`. Its commercial-card
button uses `VITE_MIDMARKET_CARDS_URL` when configured, opens in the same tab, and never forwards the
host session ID. The isolated workspace Exit action returns to `/`.