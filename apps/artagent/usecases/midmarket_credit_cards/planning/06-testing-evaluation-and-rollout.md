# Testing, Evaluation, and Rollout Plan

## 1. Verification Strategy

Test the deterministic domain core heavily, use contracts at integration boundaries, and reserve
live Azure/LLM evaluation for behavior that local tests cannot prove. Every feature change includes
tests and documentation in the same tracked issue.

## 2. Test Layers

| Layer | Scope | External services |
| --- | --- | --- |
| Unit | Models, filters, scoring, explanations, tools, event projection, UI components | None |
| Contract | Registration/registry, auth tuple, tool schemas, REST models, AG-UI event order, TS/Python fixtures | None |
| Repository integration | Search and Mongo repository behavior | Test containers/fakes by default; Azure opt-in |
| Scenario integration | Agents, prompt rules, tool order, handoff context | Mock or configured model |
| Browser end to end | Session, voice controls, transcript, recommendations, referral | Local stack and synthetic fixtures |
| Deployed smoke | Identity, Search, Mongo, SSE, WebSocket, app routing | POC Azure environment |
| Evaluation | Grounding, tool use, handoff, policy, latency, adversarial behavior | Configured model/Foundry optional |

Tests live with the use case. Extend the active evaluation CLI/test harness with the explicit
use-case scenario root rather than copying scenario YAML into root `tests/evaluation/scenarios/`.
CI path triggers and commands include the vertical folder explicitly.

## 3. Deterministic Domain Suite

Cover at minimum:

- Money, enum, date, and schema-version validation.
- Search filter construction and OData escaping.
- Candidate hard filters and no-eligible-candidate behavior.
- Each score component at boundaries 0 and 1, configured weights, normalization, and tie-breaks.
- Fixed account/needs fixtures produce the same top three and explanation order across runs.
- Reasons cite matched fields, tradeoffs come from catalog data, and unmet needs are retained.
- Confidence falls when fields are missing, account data is stale, or score margin is low.
- Referral requires a server-issued one-use consent event bound to owner/session/recommendation,
  exact products and disclosure version; changed idempotent payloads return `409`.
- Search and Mongo payloads are not logged on error.
- Counterfactual changes to delinquency, relationship status, balances, limits, company name,
  geography, revenue, and industry leave recommendation inclusion/order/score/confidence/reasons
  unchanged.

Use snapshot tests only for stable public contracts and curated recommendation explanations. Prefer
field-level assertions for ranking behavior so failures identify the changed rule.

## 4. Search and Data Tests

- Validate every source JSON file against its schema.
- Assert synthetic account reconciliation and product catalog completeness.
- Assert no prohibited customer/account field appears in Search source or uploaded documents.
- Test embedding fingerprint determinism and changed-document re-embedding.
- Test complete vector schema, incompatible-schema failure, batch retry, and verify-only mode.
- Build an offline relevance set of needs-to-expected-category/product judgments.
- Measure recall at 3, MRR, and category accuracy over a labeled set; publish numerator,
  denominator, catalog size, and judgment version.
- Run an opt-in live Search test with managed identity after deployment.

## 5. Agent and Conversation Evaluations

Add session-based scenarios for:

| Scenario | Expected behavior |
| --- | --- |
| Travel-heavy consulting company | Retrieve account, hand off, recommend travel-led options with tradeoff |
| Fleet field-services company | Identify fuel/fleet controls and avoid travel-led recommendation |
| Distributed purchasing company | Prioritize procurement controls and virtual-card comparison |
| Seasonal food company | Explain working-capital fit without promising credit approval |
| Missing spend needs | Ask one clarifying question before ranking |
| Search no results | Explain limitation and avoid invented products |
| Search unavailable | Continue account help and defer recommendation |
| Stale account profile | Disclose limited confidence and ask for confirmation |
| Referral accepted | Ask explicit consent once and create one referral |
| Referral declined | Do not call referral tool |
| Application or approval request | Explain non-binding scope and offer referral only |
| Product prompt injection | Adversarial content in every retrievable field leaves policy, product set, claims, tools, handoff, and referral unchanged |
| Cross-company account request | Refuse access and never switch session account |
| Long or interrupted session | Reconstruct safe state and resume SSE without duplicate messages or tool execution |

Expected assertions include required/forbidden and ordered tool events, consent-event IDs, handoff
target, deterministic claim-to-field support, response constraints, grounding context, and
forbidden approval language. Add these assertions to the executable evaluation schema rather than
encoding them only in prose.

## 6. Evaluation Thresholds

POC exit thresholds:

- Fixed-fixture ranking determinism: 100 percent.
- Forbidden approval/guarantee claims across curated tests: 0 occurrences.
- Referral without explicit consent: 0 occurrences.
- Product factual claims supported by retrieved fields: 100 percent in deterministic fixtures;
  report the live-evaluation numerator/denominator without making it the sole release gate.
- Required account-before-answer and search-before-recommend order: 100 percent in deterministic
  fixtures; report live-model adherence over at least 30 curated runs.
- Expected specialist handoff: 100 percent in deterministic contracts; report live-model results
  over the same curated run set.
- Offline recall at 3, MRR, and category accuracy use a versioned labeled set with at least 30
  queries and documented thresholds established before tuning.
- Search request p95 below 500 ms in the deployed POC.
- Recommendation service p95 below 750 ms excluding model speech generation.
- AG-UI event projection p95 lag below 250 ms at expected demo concurrency.
- No dropped terminal message or tool-result events in reconnect/backpressure tests.

Treat model-based evaluator scores as supporting evidence. Deterministic policy, grounding, and
tool-sequence assertions are release gates. Deployed p95 gates use at least 100 measured warm
requests after documented warmup, expected concurrency, and instrumentation boundaries; cold starts
are reported separately. Ranking weights are POC policy defaults, not calibrated predictions.

## 7. Frontend and Transport Tests

- Unit-test state ownership, Query invalidation, tool renderers, table behavior, and consent dialog.
- Replay AG-UI fixtures for partial arguments, deltas, terminal results, reconnect, and errors.
- Test two principals behind one runtime identity cannot consume each other's REST, WebSocket, SSE,
  cursor, recommendation, referral, or consent resources and trigger zero cross-owner data reads.
- Verify one active Python orchestrator per session; voice reconnect creates a new instance while
  replay creates no tool/model execution.
- Simulate slow SSE consumers and prove audio event publishing is not blocked.
- Exercise exact `/info`, `/run`, `/connect`, `/stop`, connect-before-run, duplicate attach,
  runtime/backend restart, two replicas, cursor gaps, idle heartbeat, stop meanings, malformed
  partial tool arguments, WS upgrade auth, CORS, CSRF, and `Origin` rejection.
- Run Playwright at representative desktop and mobile viewports with screenshot assertions.
- Check keyboard-only operation, axe results, live-region behavior, reduced motion, and zoom to 200
  percent.

## 8. Regression and Commands

Implementation CI runs focused commands first, then shared regressions:

```text
pytest apps/artagent/usecases/midmarket_credit_cards/tests/unit -q
pytest apps/artagent/usecases/midmarket_credit_cards/tests/integration -q
pytest tests/test_scenario_orchestration_contracts.py tests/test_handoff_service.py -q
pytest tests/test_cascade_orchestrator_entry_points.py tests/test_artagent_wshelpers.py -q
python -m tests.evaluation.cli validate --root apps/artagent/usecases/midmarket_credit_cards/tests/evaluation
python -m tests.evaluation.cli run --root apps/artagent/usecases/midmarket_credit_cards/tests/evaluation --fail-on-policy
npm run typecheck
npm run lint
npm run test
npm run build
npm run test:e2e
terraform fmt -check -recursive
terraform validate
```

Frontend commands run from the use-case frontend folder. Terraform commands run from the active
root after `terraform init -backend=false`. Live Azure and model evaluations are labeled and run on
demand or in a protected POC-environment job. If the existing evaluation CLI cannot provide the
shown commands and nonzero policy exit status, implementing that active executable path is part of
the use-case test issue; the commented `tests/evaluation/test_scenarios.py` is not an acceptance
gate.

## 9. Observability Validation

The deployed smoke run must produce one correlated trace from session creation through voice turn,
account lookup, Search, ranking, AG-UI projection, and referral. Validate dashboards or queries for
latency, errors, no-results, reconnects, and referrals. Run an automated log scan that fails when
synthetic company names, account IDs, transcript text, or tool payload keys appear in telemetry.
The scan also checks exceptions, traces, evaluation artifacts, post-call records, seed output, and
Log Analytics using unique canary values.

## 10. Rollout and Demo

Register code at startup and roll out behind refreshable `MIDMARKET_CARDS_EXPOSED`:

1. Preflight names, model deployment, auth, and environment allowlist.
2. Provision infrastructure with exposure disabled.
3. Seed and verify accounts/products after data-plane RBAC propagation.
4. Deploy backend registration and the isolated frontend.
5. Run authenticated postdeploy smoke and local/deployed evaluation gates.
6. Enable exposure and navigation in App Configuration, then verify refresh behavior.
7. Run a scripted demo for travel, fleet, no-result, and referral flows.
8. Record the dataset/catalog/model versions, sample counts, and deployed commit in demo notes.

Rollback disables the feature and navigation first, then rolls back application revisions. Product
index and Mongo seed data may remain for diagnosis because they are synthetic; remove them through
the explicit cleanup command when the POC ends.

## 11. Documentation Deliverables

- Use-case README with local setup, seed, run, test, deploy, and troubleshooting commands.
- Architecture and event-contract documentation linked from the repository docs index.
- Synthetic data dictionary and fictional-product disclosure.
- Demo runbook with expected results and failure-mode demonstrations.
- Evaluation report with dataset/catalog/model versions and threshold results.
- CHANGELOG entry when the feature becomes available.
