import { describe, expect, it } from "vitest";

import { parseSseBlock, shouldRefreshProjectionCapability } from "./projection-stream";
import { projectResourceReferences } from "./projection";
import { projectionInvalidationKeys } from "./query-client";
import {
  BROWSER_PCM_SAMPLE_RATE,
  canSendAudio,
  encodePcm16,
  pcm16ToFloat32,
  resamplePcm,
  voiceProxyUrl,
} from "./voice";

describe("live transport contracts", () => {
  it("parses retained SSE events and ignores heartbeats", () => {
    expect(parseSseBlock(": heartbeat")).toBeNull();
    expect(parseSseBlock('id: 1-0\nevent: projection_event\ndata: {"type":"RUN_STARTED"}'))
      .toEqual({ event: "projection_event", id: "1-0", data: '{"type":"RUN_STARTED"}' });
  });

  it("refreshes capabilities for privacy-preserving attach authorization failures", () => {
    expect([401, 403, 404].every(shouldRefreshProjectionCapability)).toBe(true);
    expect(shouldRefreshProjectionCapability(500)).toBe(false);
  });

  it("keeps only newest bounded resource references", () => {
    expect(projectResourceReferences([
      { type: "STATE_DELTA", payload: { delta: [{ path: "/recommendation", value: { resourceId: "r2", resourceVersion: 2 } }] } },
      { type: "STATE_DELTA", payload: { delta: [{ path: "/recommendation", value: { resourceId: "r1", resourceVersion: 1 } }] } },
    ])).toEqual({ recommendation: { resourceId: "r2", resourceVersion: 2 } });
  });

  it("bounds audio sends, preserves PCM, and routes one backend socket", () => {
    expect(canSendAudio({ readyState: WebSocket.OPEN, bufferedAmount: 10 })).toBe(true);
    expect(canSendAudio({ readyState: WebSocket.OPEN, bufferedAmount: 300_000 })).toBe(false);
    expect(BROWSER_PCM_SAMPLE_RATE).toBe(24_000);
    expect(resamplePcm(new Float32Array(480), 48_000)).toHaveLength(240);
    const encoded = encodePcm16(new Float32Array([-1, 0, 0.5]));
    expect([...pcm16ToFloat32(new Uint8Array(encoded))]).toEqual([-1, 0, expect.closeTo(0.5, 3)]);
    const url = voiceProxyUrl("/api/v1/browser/conversation?session_id=s1", "secret");
    expect(url).toContain("/ws/backend/api/v1/browser/conversation");
    expect(url).toContain("capability=secret");
  });

  it("invalidates only observed resource keys at terminal events", () => {
    const event = {
      schemaVersion: 1 as const,
      version: 1 as const,
      eventId: "event_terminal",
      sessionId: "session_test",
      agentInstanceId: "agent_test",
      turnId: null,
      sequence: 3,
      timestamp: 1,
      type: "RUN_FINISHED" as const,
      payload: {},
    };
    expect(projectionInvalidationKeys("session_test", event, {
      recommendation: { resourceId: "recommendation_test", resourceVersion: 2 },
    })).toEqual([
      ["midmarket-cards", "account", "session_test"],
      ["midmarket-cards", "recommendation", "session_test", "recommendation_test"],
    ]);
  });
});