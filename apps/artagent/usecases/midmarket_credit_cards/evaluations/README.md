# Local Evaluations

This package contains offline deterministic policy scenarios for the fictional commercial-card
vertical. It does not call a model or Azure service and does not write transcripts, tool payloads,
or event artifacts. The committed YAML contains synthetic inputs and curated expected observations
only.

Run schema validation:

```powershell
.\.venv\Scripts\python.exe -m tests.evaluation.cli validate `
  --root apps/artagent/usecases/midmarket_credit_cards/evaluations
```

Run all policy and retrieval gates:

```powershell
.\.venv\Scripts\python.exe -m tests.evaluation.cli run `
  --root apps/artagent/usecases/midmarket_credit_cards/evaluations `
  --fail-on-policy
```

The policy command exits nonzero when a scenario violates ordered/forbidden tool use, handoff,
consent-event, claim-support, approval-language, cross-owner, or replay rules. It also executes the
real deterministic ranker against a prohibited-field counterfactual.

`retrieval_judgments.yaml` contains 44 versioned fictional-product judgments. The local lexical
baseline reports recall at 3, mean reciprocal rank, and category accuracy with numerator and
denominator. Its thresholds are committed before tuning. These offline metrics protect dataset and
evaluator drift; deployed Azure AI Search measurements remain a separate release gate.

## Deployed Release Gates

After Azure deployment, export one JSON evidence file and the six required text-artifact sink
folders, then run:

```powershell
.\.venv\Scripts\python.exe -m `
  apps.artagent.usecases.midmarket_credit_cards.evaluations.deployed_gates `
  --evidence artifacts/deployed/evidence.json `
  --output artifacts/deployed/report.json `
  --canary $env:CANARY_COMPANY `
  --canary $env:CANARY_ACCOUNT `
  --canary $env:CANARY_TRANSCRIPT `
  --canary $env:CANARY_REFERRAL
```

The evidence JSON is strict camel-case with `schemaVersion: 1` and these top-level sections:

- `metadata`: azd environment, region, commit, image digests, dataset/catalog/judgment/model
  versions, UTC window, expected concurrency, warmup count, and observed principal/replica counts;
- `latency`: `search`, `recommendation`, and `projection`, each with `sourceMetric`, an explicit
  `boundary`, at least 100 per-request warm `durationMs`/`outcome` samples, and separately labeled
  `coldStartSamples`;
- `securityChecks`: passed/attempted counts and opaque evidence IDs for two-principal isolation,
  two-replica replay, cross-owner denial before reads, replay without execution, restart recovery,
  and Mongo database/collection enumeration denial;
- `artifactSinks`: one existing path for each of Application Insights, Log Analytics, post-call,
  persistence, seed, and evaluation exports.

Thresholds are fixed in the validator: Search p95 below 500 ms, recommendation p95 below 750 ms,
and append-to-browser projection p95 below 250 ms. All measured requests must succeed. The command
exits `1` when a release gate fails and `2` when evidence is incomplete or unreadable. The report
contains no canary values or business payloads.