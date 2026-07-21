export const ASSISTANT_RECOMMENDATION_DELAY_MS = 400;
export const RECOMMENDATION_QUERY_MIN_INTERVAL_MS = 3_000;

export function recommendationQueryStartMs({
  assistantStartedAtMs,
  previousQueryStartedAtMs = null,
}) {
  const afterAssistantDelay = assistantStartedAtMs + ASSISTANT_RECOMMENDATION_DELAY_MS;
  if (previousQueryStartedAtMs === null) {
    return afterAssistantDelay;
  }
  return Math.max(
    afterAssistantDelay,
    previousQueryStartedAtMs + RECOMMENDATION_QUERY_MIN_INTERVAL_MS,
  );
}