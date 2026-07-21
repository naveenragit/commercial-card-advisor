import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import {
  accountRankingSignalsSchema,
  commercialCardAccountProfileSchema,
  commercialCardNeedsSchema,
  commercialCardProductSchema,
  commercialCardProductViewSchema,
  consentEventSchema,
  projectionContractSchema,
  recommendationSetSchema,
  referralRecordSchema,
} from "../src/types/domain.ts";

const fixture = JSON.parse(
  await readFile(new URL("../../contracts/fixtures.json", import.meta.url), "utf8"),
) as Record<string, unknown>;

commercialCardAccountProfileSchema.parse(fixture.account);
commercialCardNeedsSchema.parse(fixture.needs);
commercialCardProductSchema.parse(fixture.product);
const {
  schemaVersion: _schemaVersion,
  sourceUrn: _sourceUrn,
  searchText: _searchText,
  ...productView
} = fixture.product as Record<string, unknown>;
commercialCardProductViewSchema.parse(productView);
accountRankingSignalsSchema.parse(fixture.rankingSignals);
recommendationSetSchema.parse(fixture.recommendation);
consentEventSchema.parse(fixture.consent);
referralRecordSchema.parse(fixture.referral);
projectionContractSchema.parse(fixture.projection);
const projectionEvents = (fixture.projectionEvents as unknown[]).map((event) =>
  projectionContractSchema.parse(event)
);
assert.deepEqual(
  projectionEvents.map((event) => event.sequence),
  Array.from({ length: 11 }, (_, index) => index + 1),
);
assert.equal(projectionEvents[7]?.type, "TOOL_CALL_RESULT");

const unsupportedVersion = structuredClone(fixture.product) as Record<string, unknown>;
unsupportedVersion.schemaVersion = 2;
assert.equal(commercialCardProductSchema.safeParse(unsupportedVersion).success, false);

const unknownField = structuredClone(fixture.recommendation) as Record<string, unknown>;
unknownField.untrustedDisplayText = "must not cross the boundary";
assert.equal(recommendationSetSchema.safeParse(unknownField).success, false);

const numericMoney = structuredClone(fixture.account) as {
  aggregateCreditLimit: { amount: unknown };
};
numericMoney.aggregateCreditLimit.amount = 100_000;
assert.equal(commercialCardAccountProfileSchema.safeParse(numericMoney).success, false);

const unreconciledAccount = structuredClone(fixture.account) as {
  aggregateAvailableCredit: { amount: string };
};
unreconciledAccount.aggregateAvailableCredit.amount = "74999.99";
assert.equal(
  commercialCardAccountProfileSchema.safeParse(unreconciledAccount).success,
  false,
);

console.log("Cross-language domain contracts passed");