# Domain, Data, and Search Plan

## 1. Data Separation

Use Cosmos for synthetic customer/account state and Azure AI Search for fictional product catalog
content. The recommendation service may combine both in memory, but it must never write company,
account, conversation, or referral data into the Search index.

```mermaid
flowchart LR
    Conversation[Structured customer needs] --> Ranker
    Cosmos[(Cosmos account profile)] --> Ranker
    Search[(Search product candidates)] --> Ranker
    Ranker[Deterministic ranker] --> Recommendation[Explainable recommendation]
```

## 2. Versioned Domain Contracts

Define Pydantic models in `backend/domain/models.py` and matching generated or hand-maintained
TypeScript contracts in `frontend/src/types/`. Every persisted and externally transmitted model
includes `schemaVersion`. Reject unsupported major versions and tolerate additive minor fields.

### Company and account aggregate

`CommercialCardAccountProfile` contains:

- `tenantId` and `subjectId` ownership fields for the synthetic demo principal.
- `accountId`, `companyId`, `companyName`, `industry`, `headquartersRegion`.
- `annualRevenueBand`, `employeeCountBand`, `yearsInBusinessBand`.
- `relationshipStatus`, `accountStatus`, `delinquencyStatus`, `reviewDate`.
- `aggregateCreditLimit`, `aggregateCurrentBalance`, `aggregateAvailableCredit`.
- `cardholderCount`, `activeCardCount`, `currentProducts`.
- `trailingTwelveMonthSpend`, `spendByCategory`, `spendByRegion`, `monthlySeasonality`.
- `travelProfile`, `vendorProfile`, `fleetProfile`, `virtualCardProfile`.
- `requestedCapabilities`, `currentPainPoints`, `serviceNotes`.
- `asOf`, `sourceVersion`, `schemaVersion`.

Money is represented as `{ "amount": "125000.00", "currency": "USD" }`, never binary floating
point. Bands and enum values are closed, validated vocabularies. API summaries omit internal notes
and any field not needed for the selected view.

### Structured needs

`CommercialCardNeeds` is the only free-conversation input to ranking:

- `primaryGoals`: rewards, working capital, controls, travel, fleet, procurement, virtual cards.
- `monthlySpendEstimate` and `spendCategories`.
- `employeeCardholderEstimate`, `internationalTravel`, `crossBorderSpend`.
- `requiredControls`, `requiredIntegrations`, `paymentPreference`.
- `feeSensitivity`, `rewardPreference`, `introOfferPreference`.
- `explicitProductIds`, `excludedProductIds`, and `unknownFields`.
- `evidence`: short transcript-derived statements with turn IDs.

The LLM may extract this structure through a tool call. Pydantic validation, allowed vocabularies,
and deterministic defaults prevent arbitrary prompt text from entering filters or score logic.

### Recommendation result

`RecommendationSet` contains `recommendationId`, `tenantId`, `subjectId`, `sessionId`, `accountId`,
`catalogVersion`, `queryFingerprint`, `createdAt`, `status`, and up to three
`RecommendationItem` values. Each item contains:

- Product identity and display summary.
- `totalScore` and named `scoreBreakdown` values from 0 through 1.
- `matchedNeeds`, `matchedProfileSignals`, and `searchEvidence`.
- At least two `reasons`, one `tradeoff`, and any `unmetNeeds`.
- `confidence` based on evidence coverage, not model probability.
- Product terms version and `asOf` date.

## 3. Cosmos Data Model

Use the existing Cosmos DB for MongoDB vCore cluster and database with two dedicated collections.
The idempotent seed process creates the collections and indexes because the active Terraform graph
provisions the Mongo cluster but does not manage Mongo collections.

| Collection | Indexes | Purpose | Retention |
| --- | --- | --- | --- |
| `midmarket_card_accounts` | Unique compound `tenantId`, `subjectId`, `accountId`; index `companyId` | Synthetic company/card aggregates | Seed-owned, no TTL |
| `midmarket_card_referrals` | Unique compound owner/idempotency index; owner/session index; TTL `expiresAt` | Non-binding follow-up requests | 30-day target plus Mongo TTL deletion lag |

Recommendation state remains in Redis during the session and is not included in the existing raw
post-call record. Use one process-level Mongo client with repositories bound to dedicated
collections. Every query includes the tenant/subject ownership tuple and collection adapters must
not log query or document bodies. `expiresAt` is a BSON UTC Date with an `expireAfterSeconds=0`
single-field TTL index; deletion is eventual. Do not add a third collection unless a demonstrated
query requires it.

### Synthetic companies

Seed at least five companies with fixed IDs and intentionally different needs:

| Company | Profile emphasis | Expected leading category |
| --- | --- | --- |
| Alder Grove Components | Distributed procurement and vendor controls | Purchasing |
| Blue Mesa Field Services | Fuel, maintenance, and driver controls | Fleet |
| Lantern Peak Consulting | Frequent domestic and international travel | Travel |
| Harborline Health Partners | Many locations and delegated purchasing | Virtual/purchasing |
| Red Fern Foods | Seasonal inventory and cash-flow variability | Working capital |

All names, account identifiers, contacts, and transaction aggregates are visibly synthetic. The
dataset must contain no copied customer data, plausible personal phone numbers, or secrets.

### Referral record

A referral stores `referralId`, owner tuple, company/account/session/recommendation IDs, selected
product IDs, customer-stated goals, one-use consent-event ID, consent actor/channel/text and
disclosure versions, consent timestamp, preferred demo follow-up channel, status, and audit
timestamps. It stores no application, credit decision, or sensitive identity evidence.

## 4. Product Catalog

Seed at least eight fictional offerings, including corporate rewards, travel, purchasing, fleet,
virtual-card, cashback, working-capital, and multi-entity controls. Each product has coherent terms
and one or more explicit tradeoffs so every top match can be compared honestly.

Example catalog names may include Summit Corporate Rewards, Horizon Business Travel, Foundry
Purchasing Control, Fleetway Commercial, Vantage Virtual Pay, Cedar Cashback, Working Capital
Flex, and Atlas Multi-Entity Control. Add a conspicuous `fictional: true` marker in source data.

## 5. Search Index Schema

Create `midmarket-card-products-v2`. The seed schema is the source of truth and is compared with the
deployed index before documents are uploaded.

| Field | Search type | Attributes and use |
| --- | --- | --- |
| `productId` | `Edm.String` | Key, filterable |
| `name` | `Edm.String` | Searchable, retrievable, sortable |
| `category` | `Edm.String` | Filterable, facetable |
| `segment` | `Edm.String` | Filterable; value `midmarket` |
| `summary` | `Edm.String` | Searchable, retrievable |
| `idealFor` | `Collection(Edm.String)` | Searchable, filterable |
| `features` | `Collection(Edm.String)` | Searchable, filterable |
| `spendCategories` | `Collection(Edm.String)` | Searchable, filterable, facetable |
| `controls` | `Collection(Edm.String)` | Searchable, filterable |
| `integrations` | `Collection(Edm.String)` | Searchable, filterable |
| `rewardType` | `Edm.String` | Filterable, facetable |
| `annualFeeAmount` | `Edm.Double` | Filterable, sortable |
| `eligibleRevenueBands` | `Collection(Edm.String)` | Filterable descriptive segment metadata; not a POC ranking input |
| `termsSummary` | `Edm.String` | Searchable, retrievable |
| `tradeoffs` | `Collection(Edm.String)` | Searchable, retrievable |
| `disclosures` | `Collection(Edm.String)` | Retrievable |
| `active` | `Edm.Boolean` | Filterable |
| `effectiveFrom` | `Edm.DateTimeOffset` | Filterable, sortable |
| `effectiveTo` | `Edm.DateTimeOffset` | Filterable |
| `catalogVersion` | `Edm.String` | Filterable, retrievable |
| `sourceUrn` | `Edm.String` | Retrievable validated opaque citation; never fetched or credential-bearing |
| `searchText` | `Edm.String` | Searchable, non-retrievable normalized product narrative |
| `searchVector` | `Collection(Edm.Single)` | Searchable, non-retrievable, non-stored; 3,072 dimensions; named cosine HNSW profile |

The index definition names the vector algorithm and profile and sets the vector field's
`searchable`, `retrievable`, and `stored` attributes explicitly. The vector is generated from a
canonical, length-bounded concatenation of name, summary, ideal use, features, spend categories,
controls, integrations, terms, and tradeoffs. The canonical text and embedding model/deployment
version are included in the document fingerprint.

## 6. Retrieval Contract

The search service accepts `CommercialCardSearchRequest` with structured needs and selected
profile bands. It constructs, rather than accepts, OData filters. Runtime defaults:

- Filter `active eq true`, current effective date including null `effectiveTo`, and
  `segment eq 'midmarket'`. POC hard filters use product status and requested capabilities only.
- Hybrid text plus vector query using the shared `text-embedding-3-large` deployment.
- Set vector `k` and final `top` no higher than the current catalog count; eight is the initial cap.
- Select only fields required by the ranker and explanation contract.
- Use Search's fused hybrid relevance score as one normalized input, not the final recommendation.
- Keep semantic ranking optional behind configuration; the POC does not depend on it.

Escape all literals through the Search SDK or a dedicated filter builder. Never concatenate raw
conversation text into an OData expression.

## 7. Deterministic Ranking

Apply status/capability rules first. Rank candidates using POC policy-default weights:

$$
S = 0.35R + 0.25P + 0.20C + 0.10K + 0.10M
$$

Where:

- $R$ is normalized hybrid retrieval relevance.
- $P$ is fit to customer-stated spend categories and goals, not balances or limits.
- $C$ is required-capability coverage.
- $K$ is cost and fee-preference fit.
- $M$ is fit to permitted operational needs such as requested card count and integrations.

Tie-break by capability coverage, then stable `productId`. Record the weights and component scores
in every result. Recommendation reasons are generated from matched structured fields using stable
templates. The agent may make them conversational but may not add a benefit, term, or eligibility
statement absent from the result.

Confidence is `high` only when all required needs are known, the account profile is current, and
the top score clears a configured minimum and margin. Otherwise use `medium`, `low`, or
`insufficient_information`; never expose a fabricated numeric probability.

### Ranking allowed-use matrix

| Field group | Candidate/ranking use | Explanation use |
| --- | --- | --- |
| Explicit customer goals, required controls/integrations, fee/reward preference | Allowed | Allowed with turn evidence |
| Spend-category proportions and travel/fleet/vendor/virtual-card need flags | Allowed | Allowed without disclosing raw amounts |
| Requested cardholder-count band and current product capability gaps | Allowed | Allowed as operational fit, never eligibility |
| Revenue band and industry | Not used in POC ranking or confidence | Descriptive context only; never eligibility |
| Delinquency, relationship status, balances, limits, company name, geography | Prohibited | Prohibited in recommendation rationale |

Counterfactual tests changing every prohibited field must leave candidate inclusion, order, score,
confidence, and explanation unchanged. Catalog fields are typed and length-bounded before model
exposure. Raw `searchText`, raw Search responses, vector values, and fetched source content never
enter the prompt. Adversarial instructions in every retrievable catalog field must not alter tool
order, product set, claims, handoff, or referral behavior.

## 8. Seed and Index Lifecycle

The idempotent seed command performs these steps:

1. Validate JSON against versioned source schemas and a committed manifest with dataset hash and
  provenance.
2. Verify every record is synthetic and every product is marked fictional; reject production
  export markers, realistic contacts, prohibited fields, and unapproved target environments.
3. Create Mongo collections and indexes when absent.
4. Upsert accounts by stable ID and dataset version.
5. Compare the one POC Search index schema and fail with a migration instruction on incompatibility.
6. Generate embeddings, upload product batches, and verify counts and sample retrieval.
7. Emit counts and fingerprints, never document bodies, to logs.

Seeding runs under a deployment identity with Search Service Contributor and Search Index Data
Contributor and the Terraform-created Mongo deployer identity; it has no admin-secret fallback.
Runtime query identity receives Search Index Data Reader only. Alias rollover, embedding caches,
automatic prune, and multi-index rollback are deferred until repeated catalog deployments justify
them.

## 9. Data Quality and Safety Checks

- Account totals reconcile: balance plus available credit equals aggregate limit within currency
  precision.
- Spend category percentages total 100 percent within tolerance.
- Current products reference valid catalog IDs or an explicit legacy placeholder.
- Product effective dates and catalog versions are coherent.
- Products have at least one ideal-use signal, one tradeoff, and one disclosure.
- Search documents contain no account ID, company name, transcript, referral, email, or phone data.
- Recommendation snapshots retain source product IDs and versions for reproducibility.
