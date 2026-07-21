import { QueryClient } from "@tanstack/react-query";

import type { ProjectionContract } from "../types/domain";
import { projectResourceReferences, type ProjectionReferences } from "./projection";

export const queryKeys = {
  account: (sessionId: string) => ["midmarket-cards", "account", sessionId] as const,
  products: (catalogVersion: string) =>
    ["midmarket-cards", "products", catalogVersion] as const,
  recommendation: (sessionId: string, recommendationId: string) =>
    ["midmarket-cards", "recommendation", sessionId, recommendationId] as const,
  referral: (sessionId: string, referralId: string) =>
    ["midmarket-cards", "referral", sessionId, referralId] as const,
};

export function projectionInvalidationKeys(
  sessionId: string,
  event: ProjectionContract,
  observed: ProjectionReferences,
): readonly (readonly string[])[] {
  const references = event.type === "RUN_FINISHED" || event.type === "RUN_ERROR"
    ? observed
    : projectResourceReferences([event]);
  const keys: (readonly string[])[] = [];
  if (references.account || event.type === "RUN_FINISHED" || event.type === "RUN_ERROR") {
    keys.push(queryKeys.account(sessionId));
  }
  if (references.recommendation) {
    keys.push(queryKeys.recommendation(sessionId, references.recommendation.resourceId));
  }
  if (references.referral) {
    keys.push(queryKeys.referral(sessionId, references.referral.resourceId));
  }
  return keys;
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
      refetchOnWindowFocus: false,
    },
    mutations: {
      retry: false,
    },
  },
});