import assert from "node:assert/strict";
import test from "node:test";

import {
  ASSISTANT_RECOMMENDATION_DELAY_MS,
  RECOMMENDATION_QUERY_MIN_INTERVAL_MS,
  recommendationQueryStartMs,
} from "./local-demo-scheduling.mjs";

test("recommendation queries wait 400 ms after assistant speech starts", () => {
  assert.equal(
    recommendationQueryStartMs({ assistantStartedAtMs: 1_250 }),
    1_250 + ASSISTANT_RECOMMENDATION_DELAY_MS,
  );
});

test("recommendation queries remain at least three seconds apart", () => {
  const previousQueryStartedAtMs = 2_000;

  assert.equal(
    recommendationQueryStartMs({
      assistantStartedAtMs: 4_100,
      previousQueryStartedAtMs,
    }),
    previousQueryStartedAtMs + RECOMMENDATION_QUERY_MIN_INTERVAL_MS,
  );
  assert.equal(
    recommendationQueryStartMs({
      assistantStartedAtMs: 5_500,
      previousQueryStartedAtMs,
    }),
    5_900,
  );
});