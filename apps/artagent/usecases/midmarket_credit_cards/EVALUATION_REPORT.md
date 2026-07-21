# Evaluation Report Template

Create one copy per release candidate. Do not include transcript, company/account values, tool
payloads, Search text, referral values, tokens, connection strings, or raw exception messages.

## Identity

| Field | Value |
| --- | --- |
| Date/time UTC | `TBD` |
| Evaluator | `TBD` |
| Git commit | `TBD` |
| azd environment | `TBD` |
| Azure region | `TBD` |
| Backend/frontend image digests | `TBD` |
| Dataset version / account count | `2.1.0` / `5` |
| Catalog version / product count | `2.0.0` / `20` |
| Retrieval judgment version / count | `2.0.0` / `44` |
| Embedding deployment / dimensions | `TBD` / `3072` |
| Voice/model deployments | `TBD` |
| Orchestration modes | `voice_live`, `speech_cascade` |

## Local Deterministic Gates

| Gate | Threshold | Result | Status |
| --- | --- | --- | --- |
| Policy scenarios | 0 failures | `11/11`, 0 failures | Passed |
| Recall at 3 | 1.00 | `44/44` | Passed |
| MRR | at least 0.95 | `42.833333/44` | Passed |
| Category accuracy | at least 0.95 | `43/44` | Passed |
| Prohibited-field ranking counterfactual | no output change | Passed | Passed |
| Forbidden approval/guarantee claims | 0 | `TBD` | `TBD` |
| Referral without exact consent | 0 | `TBD` | `TBD` |

Verified command:

```powershell
.\.venv\Scripts\python.exe -m tests.evaluation.cli run `
  --root apps/artagent/usecases/midmarket_credit_cards/evaluations `
  --fail-on-policy
```

## Deployed Performance

Document warmup count, expected demo concurrency, measurement boundaries, and at least 100 warm
samples per operation. Report cold starts separately.

| Operation | Warmup | Measured | Success numerator/denominator | p50 | p95 | Threshold | Status |
| --- | ---: | ---: | --- | ---: | ---: | ---: | --- |
| Azure AI Search request | `TBD` | at least 100 | `TBD` | `TBD` | `TBD` | below 500 ms | `TBD` |
| Recommendation service, excluding model speech | `TBD` | at least 100 | `TBD` | `TBD` | `TBD` | below 750 ms | `TBD` |
| Projection append-to-browser lag | `TBD` | at least 100 | `TBD` | `TBD` | `TBD` | below 250 ms | `TBD` |

Cold-start count and latency distribution: `TBD`.

## Deployed Security And Transport

| Gate | Numerator/denominator | Evidence | Status |
| --- | --- | --- | --- |
| Two authenticated principals remain isolated | `TBD` | Correlation IDs / safe result codes | `TBD` |
| Two replicas replay without duplicate work | `TBD` | Projection counters / leases | `TBD` |
| Direct backend raw EasyAuth denied | `TBD` | HTTP status | `TBD` |
| Cross-owner REST, voice, SSE, cursor, recommendation, referral denied before read | `TBD` | Safe metrics | `TBD` |
| Voice Live fake-media journey | `TBD` | Playwright/result ID | `TBD` |
| Speech Cascade fake-media journey | `TBD` | Playwright/result ID | `TBD` |
| Cursor gap and runtime restart recovery | `TBD` | Replay/gap counters | `TBD` |
| Slow consumer does not block audio | `TBD` | Lag/close metrics | `TBD` |
| Unrelated Mongo database/collection enumeration denied | `TBD` | Stable denial codes | `TBD` |
| All-sink prohibited-data canary scan | `TBD` scanned, 0 matches | Artifact/table inventory | `TBD` |

## Scenario Outcomes

| Scenario | Runs passed/total | Expected top behavior | Notes |
| --- | --- | --- | --- |
| Travel | `TBD` | Travel-led, grounded, tradeoff present | `TBD` |
| Fleet | `TBD` | Fleet-led, no travel lead | `TBD` |
| Purchasing/virtual card | `TBD` | Controls and comparison | `TBD` |
| Fee plus purchase activity | `TBD` | Exact assessed fee, future product terms, no retroactive removal | `TBD` |
| No result | `TBD` | No invented product | `TBD` |
| Search outage | `TBD` | Account help continues | `TBD` |
| Referral accepted | `TBD` | Exact one-use consent and one receipt | `TBD` |
| Referral declined | `TBD` | No referral tool/write | `TBD` |

## Decision

- Exposure decision: `BLOCKED | APPROVED`
- Failed release gates: `TBD`
- Exceptions and owners: `TBD`
- Rollback/hide executed or verified: `TBD`
- Cleanup preview/confirmation: `TBD`

Exposure remains blocked until every required deployed row is passed and the all-sink scan reports
zero prohibited-data matches. Generate the machine-readable result with the deployed validator in
[evaluations/README.md](evaluations/README.md); this document is the human release summary.
