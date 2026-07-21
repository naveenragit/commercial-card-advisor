# Frontend and Streaming Plan

## 1. Frontend Boundary

Create an isolated React 18 application in `frontend/`. Do not install React 18, Tailwind,
shadcn/ui, TanStack, or CopilotKit into the existing React 19/MUI application. The only existing-UI
change is a navigation item that opens the deployed use-case URL in the same tab.

The new application includes a small Express server in `frontend/server/` that:

- Serves the Vite production bundle.
- Mounts the exact pinned CopilotKit multi-route runtime at `/api/copilotkit` only if Phase 0 proves
  an attach-only custom runner.
- Registers `midmarket-cards` as a projection of an existing authorized session; it never starts a
  model, accepts model text, or executes a tool.
- Proxies `/api/backend/*` and `/ws/backend/*` to the shared FastAPI service.
- Handles WebSocket upgrades on the HTTP server, validates user identity and `Origin`, strips
  spoofable headers, and forwards a short-lived session capability.
- Applies EasyAuth/bearer authentication, CSRF protection for cookie-authenticated mutations,
  correlation headers, request/body limits, scoped CORS, and trusted-proxy rules.
- Exposes `/healthz` and `/readyz` without logging payloads.

The runtime has no model credentials, prompt, or server-side recommendation tools.

## 2. Package and Build Baseline

Use Vite, TypeScript strict mode, React 18, and Node 24 LTS. Phase 0 produces and commits an exact
compatibility matrix for every CopilotKit package, AG-UI package, React, Zod, Express, TypeScript,
Vite, Node, and supported import path. Pin exact versions without carets, avoid `latest` and
prereleases unless an ADR approves them, and run a reproducible compile test before integration.

Planned core dependencies:

- `react@18`, `react-dom@18`, TypeScript, Vite, and the React plugin.
- `@copilotkit/react-core`, `@copilotkit/react-ui`, and `@copilotkit/runtime` v2 entry points.
- AG-UI client packages required by the selected CopilotKit release.
- `@tanstack/react-query` v5 and `@tanstack/react-table` v8.
- shadcn/ui generated components, Tailwind CSS, Lucide React, and Zod.
- Express and the official CopilotKit Express adapter.
- Azure Identity/App Configuration clients plus the selected HTTP/WebSocket proxy packages.
- Vitest, React Testing Library, MSW, axe, and Playwright.

The lockfile is committed. Dependency versions, Node version, package manager, package scripts,
and exact runtime imports are fixed in the frontend README and multi-stage container build. The
production image compiles the Express server and starts it with `node`, not a static-file server.

## 3. Application Structure

```text
frontend/
|-- server/
|   |-- auth.ts
|   |-- config.ts
|   |-- index.ts
|   `-- runtime.ts
|-- src/
|   |-- app/
|   |   |-- App.tsx
|   |   |-- providers.tsx
|   |   `-- routes.tsx
|   |-- components/
|   |   `-- ui/
|   |-- features/
|   |   |-- account/
|   |   |-- call/
|   |   |-- companies/
|   |   |-- conversation/
|   |   |-- products/
|   |   |-- recommendations/
|   |   `-- referrals/
|   |-- hooks/
|   |-- lib/
|   |   |-- api.ts
|   |   |-- query-client.ts
|   |   `-- session.ts
|   |-- types/
|   `-- main.tsx
|-- tests/
|-- Dockerfile
|-- components.json
|-- package.json
`-- vite.config.ts
```

Feature modules own components, queries, schemas, and tests for their domain. `components/ui`
contains generated shadcn primitives only. Do not create a generic design-system wrapper around
shadcn or CopilotKit.

## 4. Experience Design

The first screen is the actual call workspace, not a landing page. Use a restrained commercial
banking visual direction with high contrast, clear account context, and limited decoration.

### Desktop workspace

- A compact top bar shows product name, synthetic-data badge, connection status, and exit action.
- A narrow left rail contains demo company selection, call controls, mode selector, and call state.
- The central column contains the live transcript and text input.
- The right work area contains account summary, current cards/spend, recommendation progress, top
  matches, comparison, and referral confirmation.
- Use full-height unframed regions separated by borders. Cards are reserved for repeated products,
  confirmation dialogs, and discrete status items; do not nest cards.

### Mobile workspace

- Keep call controls and current speaker visible in a stable top region.
- Use tabs for Conversation, Account, and Recommendations.
- Put comparison in a full-screen sheet with horizontal table overflow.
- Keep touch targets at least 44 pixels and preserve transcript input above the software keyboard.

### Expected controls

- Use Lucide icons with tooltips for mute, end call, compare, refresh, and close actions.
- Use a segmented control for orchestration mode when exposed in the POC.
- Use tables for current cards/spend and product comparison.
- Use a confirmation dialog for referral consent and a visible receipt after success.
- Display Search or account degradation inline with retry action; do not replace the whole app.

Typography must use an expressive but readable bundled or web-safe licensed family, not a default
system stack. Define CSS color, spacing, shadow, and typography variables. Use no decorative orbs,
oversized hero text, or marketing copy.

## 5. State Ownership

| State | Owner | Examples |
| --- | --- | --- |
| REST server state | TanStack Query | Companies, account, products, recommendations, referrals |
| Live projection state | CopilotKit/AG-UI | Messages, tool/activity status, active agent, resource IDs/versions |
| Audio transport state | Dedicated voice hook | Media stream, mute, input level, WebSocket lifecycle |
| URL/session identity | Router plus session module | `sessionId`, selected demo company |
| Ephemeral presentation | Local React state | Active tab, open dialog, selected comparison rows |

AG-UI state contains references and monotonic projection versions, not complete account, product,
recommendation, or referral resources. Terminal events invalidate exact Query keys. A REST response
older than the latest observed projection version cannot replace newer UI state. Do not copy Query
data into component state or use CopilotKit shared state for form drafts.

## 6. AG-UI Integration

Use the APIs and import paths proven by the pinned Phase 0 matrix. The custom runner owns exact
`/info`, `/run`, `/connect`, and `/stop` behavior; a stock `HttpAgent` or in-memory runner is not
assumed to implement passive, cross-replica replay. Include a safe default renderer during
development; production renders unknown tools as a generic operation status without raw
arguments/results.

| Tool/event | UI projection |
| --- | --- |
| `midmarket_card_account_get` | Account activity plus resource ID/version; Query loads the panel |
| `midmarket_card_products_search` | Search progress and candidate count, no internal query |
| `midmarket_card_recommendations_create` | Recommendation activity plus resource ID/version |
| `midmarket_card_products_compare` | Comparison table selection and completion |
| `midmarket_card_referral_create` | Consent activity plus referral ID/version |
| `agent_handoff` | Active specialist label in transcript header |
| `service_degraded` | Scoped warning and retry affordance |

Tool render parameters use Zod schemas matching backend contracts. Renderers use partial schemas
or `safeParse` while arguments stream and apply strict schemas only after argument completion.
`TOOL_CALL_END` means argument streaming ended; success is displayed only after a matching
`TOOL_CALL_RESULT` with the required IDs and serialized content. State deltas are ordered RFC 6902
operations and custom events use the pinned AG-UI `CUSTOM` shape.

## 7. Voice and Text Flow

Session startup order:

1. Select a synthetic company.
2. Create an authenticated backend session and receive the server-minted `sessionId`, short-lived
  attach capabilities, voice URL, and AG-UI metadata.
3. Attach CopilotKit with `threadId=sessionId` and establish the resumable SSE projection.
4. Open the existing browser voice WebSocket with the same session and scenario.
5. Enable microphone controls only after both paths report ready.

Voice and text input stay on the same authenticated WebSocket. AG-UI routes never submit text in
the POC. The UI disables concurrent submissions while a turn is active and labels projection
detach, turn cancellation, and call termination as separate actions only when each backend
operation is supported.

If SSE disconnects, the call stays active and the UI reconnects with bounded exponential backoff,
jitter, and an explicit cursor passed through the custom runner. If the voice WebSocket
disconnects, audio controls stop immediately and reconnect requires explicit user action; a new
`agentInstanceId` rehydrates safe state because the prior live model connection ended. A cursor gap
loads message/state snapshots before new live events and never duplicates a user message or tool.

The browser and proxy use bounded audio queues, `WebSocket.bufferedAmount` thresholds, and a stable
slow-consumer close code. The Express server defines SSE heartbeat/timeout behavior, readiness,
graceful shutdown, body limits, static cache rules, and SPA-fallback exclusions.

## 8. Query and Table Conventions

- Query keys start with `['midmarket-cards', resource, identity]`.
- Centralize query options per feature and use `useQuery` at component boundaries.
- Set explicit stale times: product catalog longer than session/account projection.
- Retry idempotent GET requests for transient failures only; never automatically retry referral
  creation without its idempotency key.
- Product and current-card tables define stable column IDs, keyboard-accessible sorting, and clear
  empty/loading/error rows.
- Use TanStack Table for behavior and shadcn table primitives for markup; do not put data-fetching
  logic in column definitions.

## 9. Accessibility and Privacy

- Meet WCAG 2.2 AA contrast, focus visibility, keyboard order, and accessible-name requirements.
- Announce call state, connection loss, new recommendations, and referral completion through
  appropriate live regions without announcing every streaming token.
- Provide text equivalents for audio status and never depend on color alone.
- Mask account identifiers and balances where the POC view does not require them.
- Do not persist transcript, account data, or recommendation payloads in local storage.
- Session storage may contain only the opaque session ID and non-sensitive UI preferences.
- Use `100dvh`, safe-area insets, software-keyboard-aware input placement, semantic tabs, transcript
  `role="log"` with final-message announcements only, `aria-busy` operation status, and focus
  restoration after comparison/referral dialogs.

## 10. Frontend Verification

- Typecheck, lint, unit, accessibility, and production build commands run in CI.
- MSW tests cover startup, account, recommendation, no-result, error, and referral flows.
- AG-UI contract tests replay captured synthetic event fixtures and assert tool/state rendering.
- Playwright tests cover desktop and mobile call journeys, reconnect, comparison, and consent.
- Playwright screenshots and browser-console assertions verify no overlap, clipped text, blank
  regions, failed assets, hydration errors, or unhandled network errors.
- Existing React 19 application builds and its navigation test confirms the use-case destination.
- Navigation is a refreshable feature-gated same-tab external URL, carries no existing session ID,
  has a configured return URL, and supports SPA deep links without falling through API routes.
