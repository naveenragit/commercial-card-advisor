# Commercial-card agents

This vertical contributes two YAML-first agents and no Python agent subclasses:

- `MidmarketCardRepresentative` grounds synthetic account facts and discovers needs.
- `MidmarketCardProductAdvisor` searches, ranks, compares, and requests non-binding follow-up.

The `midmarket_credit_cards` scenario owns both directed handoffs. They are discrete and preserve
conversation context. Generic handoff is restricted to the same two scenario agents.

All five `midmarket_card_*` tools receive identity, session, account, repositories, and projection
through `ToolExecutionContext`; those fields are absent from model schemas. Account reads resolve
the session-bound demo selector to an internal synthetic source owner. Recommendations remain
owned by the authenticated session principal. Referral creation consumes an opaque, short-lived,
one-use server consent event and cannot accept a model-authored consent flag.

Tool projection contains bounded resource IDs, monotonic resource versions, product IDs, and
counts only. Full account, product, recommendation, and referral resources remain REST-owned.

Focused validation:

```powershell
$env:PYTHONPATH='.'
.\.venv\Scripts\python.exe -m pytest tests\test_midmarket_tools.py tests\test_midmarket_agents_and_scenario.py tests\test_midmarket_recommendation_service.py tests\test_midmarket_referrals.py -q
```