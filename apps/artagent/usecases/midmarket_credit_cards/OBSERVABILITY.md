# Observability, Security, and Privacy

The commercial-card vertical uses the repository's existing OpenTelemetry and Azure Monitor
pipeline. It does not create a second exporter or telemetry client. Correlation flows through the
active voice session and spans may contain only opaque session/correlation IDs, scenario,
orchestration mode, active agent, stable operation/result codes, versions, counts, and durations.

## Privacy Boundary

For authenticated `midmarket_credit_cards` voice sessions:

- shared runtime logs are replaced with a stable payload-free event;
- transcript previews and `speech.text` are disabled on turn spans;
- operation spans disable automatic exception recording and use stable error status codes;
- raw post-call conversation persistence is disabled;
- retained Redis projection contains bounded display-safe events and enforces TTL, count, and byte
  limits;
- tool arguments/results, Search text/vectors/responses, account/referral fields, tokens,
  connection strings, and raw SDK exception bodies are prohibited from logs and traces.

## Metrics

Operation metrics use `midmarket_cards.<operation>.*` for `account`, `embedding`, `search`,
`ranking`, `recommendation`, `tool`, and `referral`. Each operation exposes latency, count, error,
timeout, cancellation, and bounded result metadata where applicable. Projection metrics expose
append, attach, reconnect, replay, gap, and lag behavior under `midmarket.cards.projection.*`.

Example Application Insights query:

```kusto
customMetrics
| where name startswith "midmarket_cards." or name startswith "midmarket.cards.projection."
| summarize Samples=count(), P95=percentile(value, 95), Total=sum(value)
    by name, bin(timestamp, 5m)
| order by timestamp desc
```

Correlated operation spans:

```kusto
dependencies
| where name startswith "midmarket_cards."
| project timestamp, operation_Id, name, duration, success, resultCode, customDimensions
| order by timestamp asc
```

## Canary Scan

Generate unique synthetic canaries for company/account values, user/assistant transcript text,
Search needs, tool payloads, referral values, and exception text. Export local telemetry captures,
post-call records, seed output, and evaluation artifacts as UTF-8 text, then run:

```powershell
.\.venv\Scripts\python.exe -m apps.artagent.usecases.midmarket_credit_cards.backend.privacy_scan `
  .\artifacts\telemetry .\artifacts\postcall .\artifacts\seed .\artifacts\evaluations `
  --canary $env:CANARY_COMPANY --canary $env:CANARY_ACCOUNT `
  --canary $env:CANARY_TRANSCRIPT --canary $env:CANARY_REFERRAL
```

The command exits `1` on a match and `2` when a requested artifact cannot be scanned. It prints
only the artifact path and canary index, never the canary or surrounding content. The deployed gate
exports the matching Log Analytics tables and live persistence artifacts and scans them with this
same command.

## Deployed Evidence Boundary

Use the validator documented in [evaluations/README.md](evaluations/README.md) after workload and
security execution. Preserve per-request samples; do not submit only an Azure Monitor aggregate.

| Gate | Source and unit | Boundary |
| --- | --- | --- |
| Search | `midmarket_cards.search.latency`, milliseconds | One Azure AI Search repository request. |
| Recommendation | `midmarket_cards.recommendation.latency`, milliseconds | Owner-bound account read through Search, ranking, and recommendation persistence; excludes model speech. |
| Projection | browser/load-harness measurement, milliseconds | Retained append timestamp through browser receipt. Backend `midmarket.cards.projection.lag` is whole replay-age seconds and is supporting evidence only. |

Run documented warmup before collecting at least 100 warm samples for each row. Keep cold starts in
`coldStartSamples`; they are reported but do not alter warm p95. Export all relevant Application
Insights and Log Analytics tables for the same UTC window, plus post-call, persistence, seed, and
evaluation artifacts, before running the all-sink canary gate.

## Synthetic-Only Mongo POC Exception

The shared Cosmos DB for MongoDB vCore cluster currently grants the backend identity broad root
privileges on `admin` and permits broad public firewall access. This is a synthetic-only POC
exception and is not database least privilege. Compensating controls are:

- Entra OIDC only; no native root credentials are available to application code;
- one process-owned Mongo client;
- a runtime database/collection scope that permits only the configured application database,
  `midmarket_card_accounts`, and `midmarket_card_referrals`;
- complete owner tuples on account and referral reads;
- negative local tests that reject foreign databases/collections before driver access;
- deployed monitoring and negative enumeration tests in the post-deployment security gate.

Production or real-data use is blocked until the Mongo role and network boundary are narrowed or a
dedicated cluster is used. Local controls do not prove that the broad Azure principal lacks direct
database privilege; the deployed gate must verify the running application cannot enumerate or
mutate unrelated databases or collections.