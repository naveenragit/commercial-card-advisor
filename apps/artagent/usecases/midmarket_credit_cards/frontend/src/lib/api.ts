import { z } from "zod";

import {
  commercialCardFeeAssessmentSchema,
  commercialCardProductViewSchema,
  commercialCardTransactionSchema,
  currentCardSnapshotSchema,
  moneySchema,
  projectionContractSchema,
  syntheticCustomerSchema,
} from "../types/domain";

const API_ROOT = "/api/backend/api/v1/usecases/midmarket-credit-cards";
const CALLS_ROOT = "/api/backend/api/v1/calls";

const demoCompanySchema = z.strictObject({
  accountId: z.string().min(3).max(128),
  companyId: z.string().min(3).max(128),
  companyName: z.string().min(1).max(160),
  customerName: z.string().min(1).max(160),
  customerRole: z.string().min(1).max(160),
  synthetic: z.literal(true),
});

const sessionSchema = z.strictObject({
  sessionId: z.string().uuid(),
  accountId: z.string().min(3).max(128),
  scenario: z.literal("midmarket_credit_cards"),
  orchestrationMode: z.enum(["voice_live", "speech_cascade"]),
  expiresAt: z.number().int().positive(),
  voiceWebsocketUrl: z.string().startsWith("/api/v1/browser/conversation?"),
  agUiAgentId: z.literal("midmarket-cards"),
  capabilities: z.strictObject({ voice: z.string().min(1), projection: z.string().min(1) }),
});

const sessionSnapshotSchema = z.strictObject({
  sessionId: z.string().min(3).max(128),
  accountId: z.string().min(3).max(128),
  scenario: z.literal("midmarket_credit_cards"),
  orchestrationMode: z.enum(["voice_live", "speech_cascade"]),
  expiresAt: z.number().int().positive(),
  cursor: z.string().nullable(),
  gap: z.boolean(),
  events: z.array(projectionContractSchema).max(100),
});

const resetSessionSchema = z.strictObject({
  sessionId: z.string().uuid(),
  reset: z.literal(true),
});

const voiceLiveWarmupSchema = z.strictObject({
  sessionId: z.string().uuid(),
  ready: z.boolean(),
});

const accountSummarySchema = z.strictObject({
  accountId: z.string(),
  companyId: z.string(),
  companyName: z.string(),
  synthetic: z.literal(true),
  industry: z.string(),
  headquartersRegion: z.string(),
  annualRevenueBand: z.string(),
  employeeCountBand: z.string(),
  relationshipStatus: z.string(),
  accountStatus: z.string(),
  delinquencyStatus: z.string(),
  aggregateCreditLimit: moneySchema,
  aggregateCurrentBalance: moneySchema,
  aggregateAvailableCredit: moneySchema,
  cardholderCount: z.number().int(),
  activeCardCount: z.number().int(),
  currentProducts: z.array(z.string()),
  customer: syntheticCustomerSchema,
  currentCards: z.array(currentCardSnapshotSchema).min(1).max(20),
  recentTransactions: z.array(commercialCardTransactionSchema).min(1).max(20),
  feeAssessments: z.array(commercialCardFeeAssessmentSchema).min(1).max(12),
  trailingTwelveMonthSpend: moneySchema,
  spendByCategory: z.record(z.string(), z.string()),
  needProfile: z.record(z.string(), z.boolean()),
  requestedCapabilities: z.array(z.string()),
  currentCapabilityGaps: z.array(z.string()),
  currentPainPoints: z.array(z.string()),
  reviewDate: z.string(),
  asOf: z.string(),
});

const recommendationItemSchema = z.strictObject({
  productId: z.string(),
  productName: z.string(),
  productSummary: z.string(),
  totalScore: z.number().min(0).max(1),
  scoreBreakdown: z.record(z.string(), z.number()),
  matchedNeeds: z.array(z.string()),
  matchedProfileSignals: z.array(z.string()),
  searchEvidence: z.array(z.string()),
  reasons: z.array(z.string()),
  tradeoff: z.string(),
  unmetNeeds: z.array(z.string()),
  confidence: z.string(),
  termsVersion: z.string(),
  termsAsOf: z.string(),
});

const recommendationSchema = z.strictObject({
  recommendationId: z.string(),
  sessionId: z.string(),
  accountId: z.string(),
  catalogVersion: z.string(),
  createdAt: z.string(),
  status: z.string(),
  items: z.array(recommendationItemSchema).max(3),
});

const consentEventSchema = z.strictObject({
  consentEventId: z.string(),
  sessionId: z.string(),
  accountId: z.string(),
  recommendationId: z.string(),
  productIds: z.array(z.string()).min(1).max(3),
  actor: z.literal("customer"),
  channel: z.literal("ui"),
  consentText: z.string(),
  disclosureVersions: z.array(z.string()).min(1).max(8),
  consentedAt: z.string(),
  expiresAt: z.string(),
});

const referralSchema = z.strictObject({
  referralId: z.string(),
  companyId: z.string(),
  accountId: z.string(),
  sessionId: z.string(),
  recommendationId: z.string(),
  selectedProductIds: z.array(z.string()).min(1).max(3),
  customerGoals: z.array(z.string()).min(1).max(7),
  consentEventId: z.string(),
  consentChannel: z.literal("ui"),
  disclosureVersions: z.array(z.string()).min(1).max(8),
  preferredFollowUpChannel: z.string(),
  status: z.string(),
  createdAt: z.string(),
  expiresAt: z.string(),
});

const outboundCallSchema = z.strictObject({
  call_id: z.string().min(1),
  status: z.string().min(1),
  target_number: z.string().regex(/^\+[1-9]\d{1,14}$/),
  message: z.string().min(1),
  streaming_mode: z.enum(["media", "transcription", "voice_live"]).nullable(),
  initiated_at: z.string().nullable(),
  details: z.record(z.string(), z.unknown()).nullable(),
});

const callHangupSchema = z.strictObject({
  call_id: z.string().min(1),
  status: z.string().min(1),
  message: z.string().min(1),
});

export type DemoCompany = z.infer<typeof demoCompanySchema>;
export type LiveSession = z.infer<typeof sessionSchema>;
export type SessionSnapshot = z.infer<typeof sessionSnapshotSchema>;
export type AccountSummary = z.infer<typeof accountSummarySchema>;
export type Recommendation = z.infer<typeof recommendationSchema>;
export type ConsentEvent = z.infer<typeof consentEventSchema>;
export type Referral = z.infer<typeof referralSchema>;
export type OutboundCall = z.infer<typeof outboundCallSchema>;

let csrfToken: string | null = null;

async function responseJson(response: Response): Promise<unknown> {
  const value: unknown = await response.json();
  if (!response.ok) {
    throw new Error(
      typeof value === "object" && value !== null && "message" in value
        ? String(value.message)
        : "Request failed",
    );
  }
  return value;
}

export async function getCsrfToken(): Promise<string> {
  if (csrfToken) {
    return csrfToken;
  }
  const value = z.strictObject({ token: z.string().min(32) }).parse(
    await responseJson(await fetch("/api/csrf", { credentials: "same-origin" })),
  );
  csrfToken = value.token;
  return csrfToken;
}

export async function apiGet<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  return schema.parse(await responseJson(await fetch(`${API_ROOT}${path}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  })));
}

export async function apiPost<T>(
  path: string,
  body: unknown,
  schema: z.ZodType<T>,
  headers: Readonly<Record<string, string>> = {},
): Promise<T> {
  return schema.parse(await responseJson(await fetch(`${API_ROOT}${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": await getCsrfToken(),
      ...headers,
    },
    body: JSON.stringify(body),
  })));
}

async function apiDelete<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  return schema.parse(await responseJson(await fetch(`${API_ROOT}${path}`, {
    method: "DELETE",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "X-CSRF-Token": await getCsrfToken(),
    },
  })));
}

async function backendPost<T>(
  path: string,
  body: unknown,
  schema: z.ZodType<T>,
): Promise<T> {
  return schema.parse(await responseJson(await fetch(path, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": await getCsrfToken(),
    },
    body: JSON.stringify(body),
  })));
}

export const api = {
  companies: () => apiGet("/demo-companies", z.array(demoCompanySchema).max(20)),
  createSession: (accountId: string, orchestrationMode: "voice_live" | "speech_cascade") =>
    apiPost("/sessions", { accountId, orchestrationMode }, sessionSchema),
  refreshSession: (sessionId: string) =>
    apiPost(`/sessions/${encodeURIComponent(sessionId)}/capabilities`, {}, sessionSchema),
  prewarmVoiceLive: (sessionId: string) =>
    apiPost(
      `/sessions/${encodeURIComponent(sessionId)}/voice-live/warmup`,
      {},
      voiceLiveWarmupSchema,
    ),
  resetSession: (sessionId: string) =>
    apiDelete(`/sessions/${encodeURIComponent(sessionId)}`, resetSessionSchema),
  session: (sessionId: string) =>
    apiGet(`/sessions/${encodeURIComponent(sessionId)}`, sessionSnapshotSchema),
  account: (sessionId: string) =>
    apiGet(`/sessions/${encodeURIComponent(sessionId)}/account-summary`, accountSummarySchema),
  product: (sessionId: string, productId: string) => apiGet(
    `/products/${encodeURIComponent(productId)}?sessionId=${encodeURIComponent(sessionId)}`,
    commercialCardProductViewSchema,
  ),
  recommendation: (sessionId: string, recommendationId: string) => apiGet(
    `/recommendations/${encodeURIComponent(recommendationId)}?sessionId=${encodeURIComponent(sessionId)}`,
    recommendationSchema,
  ),
  consent: (sessionId: string, recommendationId: string, productIds: string[]) => apiPost(
    "/consent-events",
    { sessionId, recommendationId, productIds, channel: "ui", confirmed: true },
    consentEventSchema,
  ),
  referral: (
    sessionId: string,
    recommendationId: string,
    productIds: string[],
    customerGoals: string[],
    consent: ConsentEvent,
    idempotencyKey: string,
  ) => apiPost(
    "/referrals",
    {
      sessionId,
      recommendationId,
      selectedProductIds: productIds,
      customerGoals,
      consentEventId: consent.consentEventId,
      disclosureVersions: consent.disclosureVersions,
      preferredFollowUpChannel: "secure_message",
    },
    referralSchema,
    { "Idempotency-Key": idempotencyKey },
  ),
  referralReceipt: (sessionId: string, referralId: string) => apiGet(
    `/referrals/${encodeURIComponent(referralId)}?sessionId=${encodeURIComponent(sessionId)}`,
    referralSchema,
  ),
  initiatePhoneCall: (sessionId: string, targetNumber: string) => backendPost(
    `${CALLS_ROOT}/initiate`,
    {
      target_number: targetNumber,
      streaming_mode: "voice_live",
      record_call: false,
      context: {
        browser_session_id: sessionId,
        streaming_mode: "voice_live",
        record_call: false,
      },
    },
    outboundCallSchema,
  ),
  terminatePhoneCall: (sessionId: string, callId: string) => backendPost(
    `${CALLS_ROOT}/terminate`,
    { call_id: callId, session_id: sessionId, reason: "operator_requested" },
    callHangupSchema,
  ),
};

export const liveSchemas = { sessionSchema, sessionSnapshotSchema };