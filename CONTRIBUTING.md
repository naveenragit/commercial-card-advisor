# Contributing

Use Python 3.11, Node.js 24, npm 10.9.3, `uv`, and Terraform 1.x.

## Setup

```powershell
uv sync --extra dev
Set-Location apps/artagent/usecases/midmarket_credit_cards/frontend
npm ci
```

## Required Checks

Run the checks that cover your change. Before opening a pull request, the normal focused gate is:

```powershell
uv run pytest tests/test_midmarket_domain_models.py tests/test_midmarket_tools.py -q
terraform -chdir=infra/terraform fmt -check -diff
terraform -chdir=infra/terraform init -backend=false -input=false
terraform -chdir=infra/terraform validate

Set-Location apps/artagent/usecases/midmarket_credit_cards/frontend
npm run build
```

Use `ruff` and Black for touched Python files. Preserve the YAML-first agent model, scenario-owned
handoffs, pooled service clients, async I/O, and owner-bound session/tool contracts.

## Safety Rules

- Never commit real customer, account, transaction, phone, or product data.
- Never commit `.env`, azd environment state, Terraform state, credentials, tokens, or private
  keys.
- Keep account and transcript evidence out of Azure AI Search; Search is product-only.
- Do not weaken exact consent, owner binding, projection validation, or tool-context controls.
- Treat POC identity mode as demo-only and do not represent it as production authentication.

Document user-facing or deployment changes and include the exact tests run in the pull request.