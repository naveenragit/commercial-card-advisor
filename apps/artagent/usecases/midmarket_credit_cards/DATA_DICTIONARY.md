# Synthetic Data Dictionary

All records in this vertical are hand-authored for demonstration. Names, balances, limits, spend,
needs, products, fees, terms, and expected outcomes are fictional. None may be represented as a
real customer fact, bank product, offer, approval, guarantee, or calibrated eligibility signal.

## Dataset Manifest

| Item | Version/count | Storage |
| --- | --- | --- |
| Dataset | `2.1.0` | Committed JSON plus manifest hashes |
| Synthetic customer/account profiles | 5, with 30 recent transactions and 6 fee assessments | Mongo `midmarket_card_accounts` |
| Fictional products | 20 | Search `midmarket-card-products-v2` |
| Retrieval judgments | 44, judgment `2.0.0` | Committed evaluation YAML |
| Projection contract | schema/version `1` | Bounded Redis Streams |

Allowed seed environments are `development`, `test`, `demo`, and `poc`. The manifest hash check
must pass before any write.

## Account Profile

| Field group | Examples | Use and disclosure |
| --- | --- | --- |
| Internal owner tuple | `tenantId`, `subjectId` | Seed/source lookup only; never returned by safe REST, projected, searched, or logged. |
| Synthetic identity | `accountId`, `companyId`, `companyName`, `synthetic` | Session binds one allowlisted account. Safe REST omits source owner data; telemetry must not contain values. |
| Company bands | `industry`, `headquartersRegion`, `annualRevenueBand`, `employeeCountBand`, `yearsInBusinessBand` | Synthetic context. Prohibited ranking counterfactual fields cannot change product order. |
| Relationship state | `relationshipStatus`, `accountStatus`, `delinquencyStatus` | Account help only; never used to claim eligibility or approval. |
| Aggregate amounts | credit limit, current balance, available credit, trailing 12-month spend | Exact USD decimal strings. Balance plus available credit must equal limit. |
| Card footprint | `cardholderCount`, `activeCardCount`, `currentProducts` | Aggregate synthetic values; active cards cannot exceed cardholders. |
| Caller and current card | synthetic caller name/role, card display name, last four, tier, payment type, current fee/reward summary | Display-safe demo context returned by the account tool/API; never searched or ranked directly. |
| Recent transactions | six bounded purchases or cash advances per account with date, merchant, category, amount, location, card last four, and optional original currency | Grounds fee and spend-category discussion. This is a recent sample, not a statement or transaction system of record. |
| Fee assessments | additional-card, annual-program, cash-advance, foreign-transaction, late-payment, and returned-payment examples | Exact synthetic amount, explanation, optional linked transaction/basis/rate, and posted/credited status. A credit requires an explicit caller request and exists only in the owner-bound demo session. |
| Spend/needs | `spendByCategory`, `needProfile`, requested capabilities, gaps, pain points | Explainable recommendation inputs. Spend percentages total 100. |
| Restricted notes | `serviceNotes`, `sourceVersion` | Never returned by account-summary REST or included in Search/projection/telemetry. |
| Freshness | `reviewDate`, `asOf` | Drives stale-data disclosure and confidence. |

No account numbers beyond fictional card last four, tax identifiers, contact details, health
information, real fleet records, or production exports are present. Every caller name is invented
for the demonstration.

## Fictional Product

| Field group | Examples | Search behavior |
| --- | --- | --- |
| Identity/version | `productId`, `name`, `fictional`, `catalogVersion`, `termsVersion`, `sourceUrn` | Search key and versioned evidence. Every record has `fictional: true`. |
| Applicability | `category`, `cardTier`, `paymentType`, `segment`, eligible revenue bands, effective dates, `active` | Hard filters use active/effective commercial products only. |
| Customer-facing content | summary, ideal-for, features, controls, integrations | Hybrid text/vector retrieval and grounded reasons. |
| Rewards/offers | reward type/unit/rate/details, welcome value/points/spend/months, introductory APR and duration | Independently retrievable and filterable where numeric; all values are fictional. |
| Fees | annual/additional-card/late/returned-payment amounts; foreign/transfer/cash-advance percentages; minimum interest; detailed fee list | Numeric fields are filterable/sortable. `feeScheduleComplete` must be true. |
| Interest | purchase APR range, purchase/transfer introductory APRs, ongoing transfer/cash/penalty APRs, grace period | Nullable values explicitly mean unavailable or not applicable. `interestTermsComplete` must be true. |
| Benefits/limits | travel benefits, protection benefits, credit-limit terms, terms summary | Searchable and retrievable; never imply eligibility, approval, or insurance. |
| Limitations | tradeoffs, disclosures | At least one tradeoff and disclosure must accompany recommendations. |
| Retrieval text | spend categories, `searchText`, embedding | Fictional catalog content only; vectors are 3,072 dimensions. |

Product categories cover rewards, travel, purchasing, fleet, virtual cards, cashback, working
capital, and multi-entity controls. The catalog includes dedicated dining, platinum travel,
executive platinum, no-fee, software, healthcare, inventory, cross-border, and event products.
Search documents must not contain account, company, owner, session, transcript, consent,
recommendation, or referral fields.

## Runtime Records

| Record | Required binding | Retention/ownership |
| --- | --- | --- |
| Session | tenant, subject, account, scenario, mode | Server-minted opaque ID in Redis; short-lived channel capabilities are independent. |
| Recommendation | tenant, subject, session, account, catalog version | Complete record stays REST/Query-owned; projection carries ID/version only. |
| Consent event | tenant, subject, session, account, recommendation, exact products/disclosures | UI-created, expires after 15 minutes, consumed exactly once. |
| Referral | tenant, subject, session, account, recommendation, consent, selected products | Non-binding, idempotent, 30-day POC retention; safe receipt omits owner claims and consent text. |
| Projection event | session, agent instance, sequence, event type | Bounded Redis replay; display-safe payloads only and no tool/model execution on attach. |

## Prohibited Sinks

The following must not contain company/account values, transcripts, Search needs/responses,
embeddings, tool payloads, referral values, secrets, tokens, connection strings, or raw SDK errors:

- application logs and OpenTelemetry attributes;
- Application Insights and Log Analytics tables;
- post-call conversation storage;
- seed output and evaluation artifacts;
- Search documents outside the fictional product schema;
- browser local/session storage except opaque session ID and mode preference.

Use [OBSERVABILITY.md](OBSERVABILITY.md) for the canary scan and the deployed all-sink gate.
