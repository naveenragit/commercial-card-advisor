import contractFixture from "../../contracts/fixtures.json";
import productFixtures from "../../data/products.json";

import {
  commercialCardAccountProfileSchema,
  commercialCardProductSchema,
  consentEventSchema,
  projectionContractSchema,
  recommendationSetSchema,
  referralRecordSchema,
} from "./types/domain";

export const workspaceFixture = {
  account: commercialCardAccountProfileSchema.parse(contractFixture.account),
  product: commercialCardProductSchema.parse(contractFixture.product),
  recommendation: recommendationSetSchema.parse(contractFixture.recommendation),
  consent: consentEventSchema.parse(contractFixture.consent),
  referral: referralRecordSchema.parse(contractFixture.referral),
  products: productFixtures.map((product) => commercialCardProductSchema.parse(product)),
  projectionEvents: contractFixture.projectionEvents.map((event) =>
    projectionContractSchema.parse(event),
  ),
};