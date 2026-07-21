# ADR-002: Use Authenticated WebSocket Plus Retained SSE Projection

## Status

Accepted for the POC on 2026-07-10.

## Context

The existing browser WebSocket must remain the only owner of customer text, audio, model
execution, and tools. Phase 0 evaluated whether CopilotKit v2 could attach passively to that run
without creating another agent execution path.

The evaluated package was `@copilotkit/runtime@2.0.0-next.1`. Its documented multi-route contract
maps `/run` to starting an agent run with `RunAgentInput`, `/connect` to an `AgentRunner` thread,
and `/stop` to stopping that runner. The stable npm line did not provide v2; the v2 package was a
prerelease, and its extracted public declarations did not expose a stable runner contract matching
the documented customization surface.

Treating `/run` as a passive attach would therefore give an execution route a misleading meaning,
and inheriting the in-memory runner would not satisfy restart or multi-replica replay. Both violate
the Phase 0 gate.

## Decision

Do not place CopilotKit in the production transport path for this POC.

- Customer audio and text use the existing authenticated browser WebSocket.
- UI projections use the owner-bound FastAPI SSE endpoint and bounded Redis Streams.
- React renders typed projection events directly and uses TanStack Query for complete resources.
- The SSE endpoint accepts no model input and cannot execute tools.
- Cursor replay reads retained events only; it never invokes the voice orchestrator.
- A future CopilotKit integration requires a stable release and an explicit passive-runner
  contract whose `/run`, `/connect`, and `/stop` semantics pass the same executable gate.

## Consequences

The frontend does not use CopilotKit hooks or runtime routes in the POC. AG-UI-compatible event
shapes may still be emitted where useful, but the application does not claim CopilotKit runtime
ownership. This preserves one conversation and gives replay/restart correctness to Redis rather
than process memory.