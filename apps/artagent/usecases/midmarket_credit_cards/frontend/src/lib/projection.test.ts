import { describe, expect, it } from "vitest";

import {
  acceptsResourceVersion,
  applyResourceReference,
  projectActivity,
  projectResourceReferences,
  projectTimeline,
} from "./projection";

describe("projection resource versions", () => {
  it("rejects duplicate and stale reference updates", () => {
    const current = {
      recommendation: { resourceId: "recommendation_new", resourceVersion: 4 },
    };

    expect(
      applyResourceReference(current, "recommendation", {
        resourceId: "recommendation_old",
        resourceVersion: 3,
      }),
    ).toBe(current);
    expect(acceptsResourceVersion(current, "recommendation", 3)).toBe(false);
    expect(acceptsResourceVersion(current, "recommendation", 4)).toBe(true);
  });

  it("projects complete messages and bounded activity without resource payloads", () => {
    const projection = projectActivity([
      { type: "TEXT_MESSAGE_START", payload: { messageId: "m1", role: "assistant" } },
      { type: "TEXT_MESSAGE_CONTENT", payload: { messageId: "m1", delta: "Supported " } },
      { type: "TEXT_MESSAGE_CONTENT", payload: { messageId: "m1", delta: "answer" } },
      { type: "TEXT_MESSAGE_END", payload: { messageId: "m1" } },
      {
        type: "CUSTOM",
        payload: { name: "agent_handoff", value: { version: 1, activeAgent: "ProductAdvisor" } },
      },
      {
        type: "TOOL_CALL_START",
        payload: {
          toolCallId: "tool-1",
          toolCallName: "midmarket_card_products_search",
        },
      },
      { type: "TOOL_CALL_END", payload: { toolCallId: "tool-1" } },
    ]);

    expect(projection.messages).toEqual([
      { messageId: "m1", role: "assistant", text: "Supported answer", complete: true },
    ]);
    expect(projection.activeAgent).toBe("ProductAdvisor");
    expect(projection.activity).toEqual([
      "Product information search · started",
      "Product information search · completed",
    ]);
    expect(JSON.stringify(projection)).not.toContain("aggregateCurrentBalance");
  });

  it("captures tool results as expandable structured entries", () => {
    const projection = projectActivity([
      {
        type: "TOOL_CALL_START",
        payload: {
          toolCallId: "tool-9",
          toolCallName: "midmarket_card_recommendations_create",
        },
      },
      {
        type: "TOOL_CALL_RESULT",
        payload: {
          toolCallId: "tool-9",
          content: "Explainable fictional product recommendation created. (recommendation_created)",
        },
      },
      { type: "TOOL_CALL_END", payload: { toolCallId: "tool-9" } },
    ]);

    expect(projection.toolActivity).toEqual([
      {
        toolCallId: "tool-9",
        label: "Recommendation ranking",
        status: "completed",
        result: "Explainable fictional product recommendation created. (recommendation_created)",
      },
    ]);
  });

  it("interleaves messages and tool calls into one chronological timeline", () => {
    const timeline = projectTimeline([
      { type: "TEXT_MESSAGE_START", payload: { messageId: "u1", role: "user" } },
      { type: "TEXT_MESSAGE_CONTENT", payload: { messageId: "u1", delta: "Why the fee?" } },
      { type: "TEXT_MESSAGE_END", payload: { messageId: "u1" } },
      { type: "TOOL_CALL_START", payload: { toolCallId: "t1", toolCallName: "midmarket_card_account_get" } },
      { type: "TOOL_CALL_ARGS", payload: { toolCallId: "t1", delta: "{\"accountId\":\"acct\"}" } },
      { type: "TOOL_CALL_RESULT", payload: { toolCallId: "t1", content: "Account loaded. (account_loaded)" } },
      { type: "TOOL_CALL_END", payload: { toolCallId: "t1" } },
      { type: "TEXT_MESSAGE_START", payload: { messageId: "a1", role: "assistant" } },
      { type: "TEXT_MESSAGE_CONTENT", payload: { messageId: "a1", delta: "The fee covers three cards." } },
      { type: "TEXT_MESSAGE_END", payload: { messageId: "a1" } },
    ]);

    expect(timeline.items).toEqual([
      { kind: "message", id: "u1", role: "user", text: "Why the fee?", complete: true },
      {
        kind: "tool",
        id: "t1",
        toolName: "midmarket_card_account_get",
        label: "Account information lookup",
        status: "completed",
        args: "{\"accountId\":\"acct\"}",
        result: "Account loaded. (account_loaded)",
      },
      { kind: "message", id: "a1", role: "assistant", text: "The fee covers three cards.", complete: true },
    ]);
  });

  it("extracts monotonic Query resource references from state deltas", () => {
    expect(projectResourceReferences([
      {
        type: "STATE_DELTA",
        payload: {
          delta: [{
            op: "replace",
            path: "/recommendation",
            value: { resourceId: "recommendation_new", resourceVersion: 4 },
          }],
        },
      },
    ])).toEqual({
      recommendation: { resourceId: "recommendation_new", resourceVersion: 4 },
    });
  });
});