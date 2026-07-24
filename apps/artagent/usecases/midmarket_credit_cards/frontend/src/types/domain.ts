import { z } from "zod";

const identifierSchema = z.string().trim().regex(/^[a-z0-9][a-z0-9_-]{2,127}$/);
const shortTextSchema = z.string().trim().min(1).max(160);
const boundedTextSchema = z.string().trim().min(1).max(500);
const decimalStringSchema = z
  .string()
  .regex(/^\d{1,16}(?:\.\d{1,2})?$/, "Expected a non-negative decimal string");
const percentageStringSchema = decimalStringSchema.refine(
  (value) => Number(value) <= 100,
  "Percentage cannot exceed 100",
);
const utcDateTimeSchema = z.iso.datetime({ offset: true });

function decimalToHundredths(value: string): bigint {
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole) * 100n + BigInt(fraction.padEnd(2, "0"));
}

export const moneySchema = z.strictObject({
  amount: decimalStringSchema,
  currency: z.literal("USD").default("USD"),
});

export const goalSchema = z.enum([
  "rewards",
  "working_capital",
  "controls",
  "travel",
  "dining",
  "fleet",
  "procurement",
  "virtual_cards",
]);

export const spendCategorySchema = z.enum([
  "travel",
  "dining",
  "fuel",
  "maintenance",
  "procurement",
  "software",
  "inventory",
  "healthcare",
  "other",
]);

export const revenueBandSchema = z.enum([
  "10m_25m",
  "25m_50m",
  "50m_100m",
  "100m_250m",
]);

export const cardholderBandSchema = z.enum([
  "1_24",
  "25_49",
  "50_99",
  "100_249",
  "250_plus",
]);

export const needProfileSchema = z.strictObject({
  travel: z.boolean().default(false),
  vendorControls: z.boolean().default(false),
  fleet: z.boolean().default(false),
  virtualCards: z.boolean().default(false),
});

export const syntheticCustomerSchema = z.strictObject({
  customerId: identifierSchema,
  fullName: shortTextSchema,
  role: shortTextSchema,
});

export const currentCardSnapshotSchema = z.strictObject({
  productId: identifierSchema,
  productName: shortTextSchema,
  cardLastFour: z.string().regex(/^\d{4}$/),
  cardTier: z.enum(["standard", "premium", "platinum", "specialty"]),
  paymentType: z.enum(["pay_in_full", "revolving", "flexible"]),
  openedOn: z.iso.date(),
  summary: boundedTextSchema,
  features: z.array(shortTextSchema).min(1).max(20),
  spendCategories: z.array(spendCategorySchema).max(12).default([]),
  controls: z.array(shortTextSchema).max(20).default([]),
  integrations: z.array(shortTextSchema).max(20).default([]),
  rewardType: z.enum(["points", "cashback", "travel", "none"]),
  rewardUnit: z.enum(["points_per_usd", "miles_per_usd", "percent_cashback", "none"]),
  baseRewardRate: percentageStringSchema,
  rewardSummary: boundedTextSchema,
  rewardDetails: z.array(boundedTextSchema).min(1).max(12),
  welcomeOfferSummary: boundedTextSchema,
  welcomeBonusPoints: z.number().int().min(0).max(1_000_000),
  welcomeBonusValueAmount: decimalStringSchema,
  welcomeBonusSpendAmount: decimalStringSchema,
  welcomeBonusSpendMonths: z.number().int().min(0).max(24),
  annualFeeAmount: moneySchema,
  additionalCardFeeAmount: decimalStringSchema,
  foreignTransactionFeePercent: percentageStringSchema,
  balanceTransferFeePercent: percentageStringSchema,
  cashAdvanceFeePercent: percentageStringSchema,
  latePaymentFeeAmount: decimalStringSchema,
  returnedPaymentFeeAmount: decimalStringSchema,
  minimumInterestChargeAmount: decimalStringSchema,
  purchaseAprMinPercent: percentageStringSchema.nullable().default(null),
  purchaseAprMaxPercent: percentageStringSchema.nullable().default(null),
  introPurchaseAprPercent: percentageStringSchema.nullable().default(null),
  introPurchaseAprMonths: z.number().int().min(0).max(36),
  balanceTransferAprPercent: percentageStringSchema.nullable().default(null),
  introBalanceTransferAprPercent: percentageStringSchema.nullable().default(null),
  introBalanceTransferMonths: z.number().int().min(0).max(36),
  cashAdvanceAprPercent: percentageStringSchema.nullable().default(null),
  penaltyAprPercent: percentageStringSchema.nullable().default(null),
  gracePeriodDays: z.number().int().min(0).max(90),
  feeTerms: z.array(boundedTextSchema).min(1).max(12),
  travelBenefits: z.array(boundedTextSchema).max(12).default([]),
  protectionBenefits: z.array(boundedTextSchema).max(12).default([]),
  creditLimitTerms: boundedTextSchema,
  termsSummary: boundedTextSchema,
  tradeoffs: z.array(boundedTextSchema).min(1).max(8),
  disclosures: z.array(boundedTextSchema).min(1).max(8),
});

export const commercialCardTransactionSchema = z
  .strictObject({
    transactionId: identifierSchema,
    postedAt: utcDateTimeSchema,
    merchantName: shortTextSchema,
    amount: moneySchema,
    category: spendCategorySchema,
    transactionType: z.enum(["purchase", "cash_advance"]).default("purchase"),
    cardLastFour: z.string().regex(/^\d{4}$/),
    merchantCity: shortTextSchema,
    merchantCountry: shortTextSchema,
    originalAmount: decimalStringSchema.nullable().default(null),
    originalCurrency: z.string().regex(/^[A-Z]{3}$/).nullable().default(null),
    status: z.enum(["posted", "pending"]).default("posted"),
  })
  .superRefine((transaction, context) => {
    if ((transaction.originalAmount === null) !== (transaction.originalCurrency === null)) {
      context.addIssue({
        code: "custom",
        message: "Original amount and currency must be provided together",
      });
    }
    if (transaction.originalCurrency === "USD") {
      context.addIssue({
        code: "custom",
        message: "Original currency is reserved for non-USD transactions",
      });
    }
  });

export const commercialCardFeeAssessmentSchema = z.strictObject({
  feeId: identifierSchema,
  feeType: z.enum([
    "additional_card",
    "annual_program",
    "cash_advance",
    "foreign_transaction",
    "late_payment",
    "returned_payment",
  ]),
  assessedAt: utcDateTimeSchema,
  amount: moneySchema,
  cardLastFour: z.string().regex(/^\d{4}$/),
  relatedTransactionId: identifierSchema.nullable().default(null),
  basisAmount: moneySchema.nullable().default(null),
  ratePercent: percentageStringSchema.nullable().default(null),
  explanation: boundedTextSchema,
  status: z.enum(["posted", "credited"]).default("posted"),
});

export const commercialCardAccountProfileSchema = z
  .strictObject({
    schemaVersion: z.literal(1).default(1),
    tenantId: identifierSchema,
    subjectId: identifierSchema,
    accountId: identifierSchema,
    companyId: identifierSchema,
    companyName: shortTextSchema,
    synthetic: z.literal(true),
    industry: shortTextSchema,
    headquartersRegion: shortTextSchema,
    annualRevenueBand: revenueBandSchema,
    employeeCountBand: z.enum(["50_99", "100_249", "250_499", "500_999"]),
    yearsInBusinessBand: z.enum(["2_4", "5_9", "10_19", "20_plus"]),
    relationshipStatus: z.enum(["new", "established", "strategic"]),
    accountStatus: z.enum(["active", "restricted"]),
    delinquencyStatus: z.enum(["current", "past_due"]),
    aggregateCreditLimit: moneySchema,
    aggregateCurrentBalance: moneySchema,
    aggregateAvailableCredit: moneySchema,
    cardholderCount: z.number().int().min(1).max(10_000),
    activeCardCount: z.number().int().min(1).max(10_000),
    currentProducts: z.array(identifierSchema).max(20),
    customer: syntheticCustomerSchema,
    currentCards: z.array(currentCardSnapshotSchema).min(1).max(20),
    recentTransactions: z.array(commercialCardTransactionSchema).min(1).max(20),
    feeAssessments: z.array(commercialCardFeeAssessmentSchema).min(1).max(12),
    trailingTwelveMonthSpend: moneySchema,
    spendByCategory: z.partialRecord(spendCategorySchema, percentageStringSchema),
    needProfile: needProfileSchema,
    requestedCardholderBand: cardholderBandSchema,
    requestedCapabilities: z.array(shortTextSchema).max(20),
    currentCapabilityGaps: z.array(shortTextSchema).max(20),
    currentPainPoints: z.array(boundedTextSchema).max(12),
    serviceNotes: z.array(boundedTextSchema).max(12).default([]),
    reviewDate: z.iso.date(),
    asOf: utcDateTimeSchema,
    sourceVersion: shortTextSchema,
  })
  .superRefine((account, context) => {
    const creditLimit = decimalToHundredths(account.aggregateCreditLimit.amount);
    const balance = decimalToHundredths(account.aggregateCurrentBalance.amount);
    const available = decimalToHundredths(account.aggregateAvailableCredit.amount);
    if (balance + available !== creditLimit) {
      context.addIssue({
        code: "custom",
        message: "Account balance and available credit must reconcile to the limit",
      });
    }
    const spendTotal = Object.values(account.spendByCategory).reduce(
      (total, value) => total + decimalToHundredths(value),
      0n,
    );
    if (spendTotal < 9_999n || spendTotal > 10_001n) {
      context.addIssue({
        code: "custom",
        message: "Spend category percentages must total 100",
      });
    }
    if (account.activeCardCount > account.cardholderCount) {
      context.addIssue({
        code: "custom",
        message: "Active card count cannot exceed cardholders",
      });
    }
    const cardLastFour = new Set(account.currentCards.map((card) => card.cardLastFour));
    const transactionIds = new Set(
      account.recentTransactions.map((transaction) => transaction.transactionId),
    );
    for (const activity of [...account.recentTransactions, ...account.feeAssessments]) {
      if (!cardLastFour.has(activity.cardLastFour)) {
        context.addIssue({ code: "custom", message: "Account activity must reference a current card" });
      }
    }
    for (const fee of account.feeAssessments) {
      if (fee.relatedTransactionId && !transactionIds.has(fee.relatedTransactionId)) {
        context.addIssue({
          code: "custom",
          message: "Fee assessment references an unknown transaction",
        });
      }
    }
  });

const needEvidenceSchema = z.strictObject({
  turnId: identifierSchema,
  statement: z.string().trim().min(1).max(240),
});

export const commercialCardNeedsSchema = z.strictObject({
  schemaVersion: z.literal(1).default(1),
  primaryGoals: z.array(goalSchema).min(1).max(7),
  monthlySpendEstimate: moneySchema.nullable().default(null),
  spendCategories: z.array(spendCategorySchema).max(12).default([]),
  employeeCardholderEstimate: z.number().int().min(1).max(10_000).nullable().default(null),
  internationalTravel: z.boolean().nullable().default(null),
  crossBorderSpend: z.boolean().nullable().default(null),
  requiredControls: z.array(shortTextSchema).max(20).default([]),
  requiredIntegrations: z.array(shortTextSchema).max(20).default([]),
  paymentPreference: z.enum(["pay_in_full", "flexible", "unknown"]).default("unknown"),
  feeSensitivity: z.enum(["low", "medium", "high", "unknown"]).default("unknown"),
  rewardPreference: z
    .enum(["points", "cashback", "travel", "none", "unknown"])
    .default("unknown"),
  introOfferPreference: z
    .enum(["important", "not_important", "unknown"])
    .default("unknown"),
  explicitProductIds: z.array(identifierSchema).max(8).default([]),
  excludedProductIds: z.array(identifierSchema).max(8).default([]),
  unknownFields: z.array(shortTextSchema).max(20).default([]),
  evidence: z.array(needEvidenceSchema).max(20).default([]),
});

const commercialCardProductObjectSchema = z.strictObject({
  schemaVersion: z.literal(1).default(1),
  productId: identifierSchema,
  name: shortTextSchema,
  fictional: z.literal(true),
  category: z.enum([
    "rewards",
    "travel",
    "purchasing",
    "fleet",
    "virtual_cards",
    "cashback",
    "working_capital",
    "multi_entity_controls",
  ]),
  cardTier: z.enum(["standard", "premium", "platinum", "specialty"]),
  paymentType: z.enum(["pay_in_full", "revolving", "flexible"]),
  segment: z.literal("midmarket").default("midmarket"),
  summary: boundedTextSchema,
  idealFor: z.array(shortTextSchema).min(1).max(12),
  features: z.array(shortTextSchema).min(1).max(20),
  spendCategories: z.array(spendCategorySchema).max(12).default([]),
  controls: z.array(shortTextSchema).max(20).default([]),
  integrations: z.array(shortTextSchema).max(20).default([]),
  rewardType: z.enum(["points", "cashback", "travel", "none"]),
  rewardUnit: z.enum(["points_per_usd", "miles_per_usd", "percent_cashback", "none"]),
  baseRewardRate: percentageStringSchema,
  rewardDetails: z.array(boundedTextSchema).min(1).max(12),
  welcomeOfferSummary: boundedTextSchema,
  welcomeBonusPoints: z.number().int().min(0).max(1_000_000),
  welcomeBonusValueAmount: decimalStringSchema,
  welcomeBonusSpendAmount: decimalStringSchema,
  welcomeBonusSpendMonths: z.number().int().min(0).max(24),
  annualFeeAmount: decimalStringSchema,
  additionalCardFeeAmount: decimalStringSchema,
  foreignTransactionFeePercent: percentageStringSchema,
  balanceTransferFeePercent: percentageStringSchema,
  cashAdvanceFeePercent: percentageStringSchema,
  latePaymentFeeAmount: decimalStringSchema,
  returnedPaymentFeeAmount: decimalStringSchema,
  minimumInterestChargeAmount: decimalStringSchema,
  purchaseAprMinPercent: percentageStringSchema.nullable().default(null),
  purchaseAprMaxPercent: percentageStringSchema.nullable().default(null),
  introPurchaseAprPercent: percentageStringSchema.nullable().default(null),
  introPurchaseAprMonths: z.number().int().min(0).max(36),
  balanceTransferAprPercent: percentageStringSchema.nullable().default(null),
  introBalanceTransferAprPercent: percentageStringSchema.nullable().default(null),
  introBalanceTransferMonths: z.number().int().min(0).max(36),
  cashAdvanceAprPercent: percentageStringSchema.nullable().default(null),
  penaltyAprPercent: percentageStringSchema.nullable().default(null),
  gracePeriodDays: z.number().int().min(0).max(90),
  feeDetails: z.array(boundedTextSchema).min(1).max(12),
  travelBenefits: z.array(boundedTextSchema).max(12).default([]),
  protectionBenefits: z.array(boundedTextSchema).max(12).default([]),
  creditLimitTerms: boundedTextSchema,
  feeScheduleComplete: z.literal(true),
  interestTermsComplete: z.literal(true),
  eligibleRevenueBands: z.array(revenueBandSchema).max(8).default([]),
  termsSummary: boundedTextSchema,
  tradeoffs: z.array(boundedTextSchema).min(1).max(8),
  disclosures: z.array(boundedTextSchema).min(1).max(8),
  active: z.boolean(),
  effectiveFrom: utcDateTimeSchema,
  effectiveTo: utcDateTimeSchema.nullable().default(null),
  catalogVersion: shortTextSchema,
  termsVersion: shortTextSchema,
  sourceUrn: z.string().regex(/^urn:midmarket-cards:catalog:[a-z0-9:_-]{3,160}$/),
  searchText: z.string().min(1).max(2_000),
});

function hasValidProductEffectiveWindow(product: {
  effectiveFrom: string;
  effectiveTo: string | null;
}): boolean {
  return product.effectiveTo === null
    || Date.parse(product.effectiveTo) > Date.parse(product.effectiveFrom);
}

export const commercialCardProductSchema = commercialCardProductObjectSchema
  .refine(
    hasValidProductEffectiveWindow,
    "Product effectiveTo must follow effectiveFrom",
  );

export const commercialCardProductViewSchema = commercialCardProductObjectSchema
  .omit({ schemaVersion: true, sourceUrn: true, searchText: true })
  .refine(
    hasValidProductEffectiveWindow,
    "Product effectiveTo must follow effectiveFrom",
  );

export const accountRankingSignalsSchema = z.strictObject({
  spendByCategory: z.partialRecord(spendCategorySchema, percentageStringSchema),
  needProfile: needProfileSchema,
  requestedCardholderBand: cardholderBandSchema,
  currentCapabilityGaps: z.array(shortTextSchema),
});

const scoreBreakdownSchema = z.strictObject({
  retrieval: z.number().min(0).max(1),
  preferenceFit: z.number().min(0).max(1),
  capabilityCoverage: z.number().min(0).max(1),
  costFit: z.number().min(0).max(1),
  operationalFit: z.number().min(0).max(1),
});

const recommendationItemSchema = z.strictObject({
  productId: identifierSchema,
  productName: shortTextSchema,
  productSummary: boundedTextSchema,
  totalScore: z.number().min(0).max(1),
  scoreBreakdown: scoreBreakdownSchema,
  matchedNeeds: z.array(shortTextSchema).max(20).default([]),
  matchedProfileSignals: z.array(shortTextSchema).max(20).default([]),
  searchEvidence: z.array(shortTextSchema).max(12).default([]),
  reasons: z.array(boundedTextSchema).min(2).max(4),
  tradeoff: boundedTextSchema,
  unmetNeeds: z.array(shortTextSchema).max(20).default([]),
  confidence: z.enum(["high", "medium", "low", "insufficient_information"]),
  termsVersion: shortTextSchema,
  termsAsOf: z.iso.date(),
});

export const recommendationSetSchema = z.strictObject({
  schemaVersion: z.literal(1).default(1),
  recommendationId: identifierSchema,
  tenantId: identifierSchema,
  subjectId: identifierSchema,
  sessionId: identifierSchema,
  accountId: identifierSchema,
  catalogVersion: shortTextSchema,
  queryFingerprint: z.string().regex(/^[a-f0-9]{64}$/),
  createdAt: utcDateTimeSchema,
  status: z.enum(["complete", "partial", "insufficient_information"]),
  items: z.array(recommendationItemSchema).max(3),
});

export const consentEventSchema = z
  .strictObject({
    schemaVersion: z.literal(1).default(1),
    consentEventId: identifierSchema,
    tenantId: identifierSchema,
    subjectId: identifierSchema,
    sessionId: identifierSchema,
    accountId: identifierSchema,
    recommendationId: identifierSchema,
    productIds: z.array(identifierSchema).min(1).max(3),
    actor: z.literal("customer"),
    channel: z.enum(["voice", "ui"]),
    consentText: boundedTextSchema,
    disclosureVersions: z.array(shortTextSchema).min(1).max(8),
    consentedAt: utcDateTimeSchema,
    expiresAt: utcDateTimeSchema,
    usedAt: utcDateTimeSchema.nullable().default(null),
  })
  .refine(
    (consent) => Date.parse(consent.expiresAt) > Date.parse(consent.consentedAt),
    "Consent expiry must follow consent time",
  );

export const referralRecordSchema = z
  .strictObject({
    schemaVersion: z.literal(1).default(1),
    referralId: identifierSchema,
    tenantId: identifierSchema,
    subjectId: identifierSchema,
    companyId: identifierSchema,
    accountId: identifierSchema,
    sessionId: identifierSchema,
    recommendationId: identifierSchema,
    selectedProductIds: z.array(identifierSchema).min(1).max(3),
    customerGoals: z.array(goalSchema).min(1).max(7),
    consentEventId: identifierSchema,
    consentChannel: z.enum(["voice", "ui"]),
    consentText: boundedTextSchema,
    consentedAt: utcDateTimeSchema,
    disclosureVersions: z.array(shortTextSchema).min(1).max(8),
    preferredFollowUpChannel: z.enum(["secure_message", "relationship_manager"]),
    status: z.enum(["requested", "acknowledged", "cancelled"]),
    createdAt: utcDateTimeSchema,
    updatedAt: utcDateTimeSchema,
    expiresAt: utcDateTimeSchema,
  })
  .refine(
    (referral) =>
      Date.parse(referral.consentedAt) <= Date.parse(referral.createdAt) &&
      Date.parse(referral.updatedAt) >= Date.parse(referral.createdAt) &&
      Date.parse(referral.expiresAt) > Date.parse(referral.createdAt),
    "Referral timestamps are inconsistent",
  );

export const projectionContractSchema = z.strictObject({
  schemaVersion: z.literal(1).default(1),
  version: z.literal(1).default(1),
  eventId: identifierSchema,
  sessionId: identifierSchema,
  agentInstanceId: identifierSchema,
  turnId: identifierSchema.nullable().default(null),
  sequence: z.number().int().min(1),
  timestamp: z.number().int().min(0),
  type: z.enum([
    "RUN_STARTED",
    "TEXT_MESSAGE_START",
    "TEXT_MESSAGE_CONTENT",
    "TEXT_MESSAGE_END",
    "TOOL_CALL_START",
    "TOOL_CALL_ARGS",
    "TOOL_CALL_END",
    "TOOL_CALL_RESULT",
    "STATE_DELTA",
    "CUSTOM",
    "RUN_FINISHED",
    "RUN_ERROR",
  ]),
  payload: z.record(z.string(), z.unknown()),
}).superRefine((event, context) => {
  const payload = event.payload;
  const stringFieldsByType: Partial<Record<typeof event.type, string[]>> = {
    RUN_STARTED: ["threadId", "runId"],
    TEXT_MESSAGE_START: ["messageId", "role"],
    TEXT_MESSAGE_CONTENT: ["messageId", "delta"],
    TEXT_MESSAGE_END: ["messageId"],
    TOOL_CALL_START: ["toolCallId", "toolCallName"],
    TOOL_CALL_ARGS: ["toolCallId", "delta"],
    TOOL_CALL_END: ["toolCallId"],
    TOOL_CALL_RESULT: ["messageId", "toolCallId", "content"],
    CUSTOM: ["name"],
    RUN_ERROR: ["message", "code"],
  };
  const invalidString = (stringFieldsByType[event.type] ?? []).some(
    (field) => typeof payload[field] !== "string" || payload[field].length === 0,
  );
  const delta = payload.delta;
  const invalidPatch = event.type === "STATE_DELTA" && (
    !Array.isArray(delta) ||
    delta.length === 0 ||
    delta.some((operation) => {
      if (typeof operation !== "object" || operation === null || Array.isArray(operation)) {
        return true;
      }
      const patch = operation as Record<string, unknown>;
      const op = patch.op;
      const required = op === "add" || op === "replace" || op === "test"
        ? ["op", "path", "value"]
        : op === "move" || op === "copy"
          ? ["op", "path", "from"]
          : ["op", "path"];
      return !["add", "remove", "replace", "move", "copy", "test"].includes(String(op)) ||
        typeof patch.path !== "string" ||
        ((op === "move" || op === "copy") && typeof patch.from !== "string") ||
        Object.keys(patch).length !== required.length ||
        required.some((field) => !(field in patch));
    })
  );
  const customValue = payload.value;
  const invalidCustom = event.type === "CUSTOM" && (
    typeof customValue !== "object" ||
    customValue === null ||
    Array.isArray(customValue) ||
    !Number.isInteger((customValue as Record<string, unknown>).version) ||
    Number((customValue as Record<string, unknown>).version) < 1
  );
  if (invalidString || invalidPatch || invalidCustom) {
    context.addIssue({
      code: "custom",
      path: ["payload"],
      message: `${event.type} projection payload is invalid`,
    });
  }
});

export type CommercialCardAccountProfile = z.infer<
  typeof commercialCardAccountProfileSchema
>;
export type CommercialCardFeeAssessment = z.infer<
  typeof commercialCardFeeAssessmentSchema
>;
export type CommercialCardTransaction = z.infer<typeof commercialCardTransactionSchema>;
export type CurrentCardSnapshot = z.infer<typeof currentCardSnapshotSchema>;
export type CommercialCardNeeds = z.infer<typeof commercialCardNeedsSchema>;
export type CommercialCardProduct = z.infer<typeof commercialCardProductSchema>;
export type AccountRankingSignals = z.infer<typeof accountRankingSignalsSchema>;
export type RecommendationSet = z.infer<typeof recommendationSetSchema>;
export type ConsentEvent = z.infer<typeof consentEventSchema>;
export type ReferralRecord = z.infer<typeof referralRecordSchema>;
export type ProjectionContract = z.infer<typeof projectionContractSchema>;