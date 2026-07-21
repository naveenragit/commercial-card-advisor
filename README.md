# Commercial Card Advisor

Commercial Card Advisor is a standalone voice and browser demonstration for mid-market
commercial-card servicing and product recommendations. An operator selects one of five synthetic
companies, places an Azure Communication Services call, and watches an evidence-backed account and
product timeline while two specialized agents handle the conversation.

This repository is a proof of concept. It is not a card application, credit decision,
underwriting system, approval, or product offer. It contains no real customer, company, account,
or product data.

## Experience

- Real phone audio through Azure Communication Services and Azure Voice Live.
- Two YAML-defined agents for account service and product advice.
- A React operator workspace with retained transcript, tool, account, and recommendation events.
- Five synthetic account profiles, 30 synthetic transactions, six fee examples, and 20 fictional
  products.
- Grounded product retrieval through Azure AI Search.
- Explicit-consent, non-binding referral creation.
- A deterministic local simulator that requires no Azure resources.

## Architecture

```mermaid
flowchart LR
    Browser[React operator workspace] --> Proxy[Authenticated Express proxy]
    Proxy --> API[FastAPI backend]
    API --> ACS[Azure Communication Services]
    Phone[Customer phone] <-->|audio| ACS
    ACS <-->|media WebSocket| API
    API <-->|speech and tools| VoiceLive[Azure Voice Live]
    API --> Search[(Azure AI Search)]
    API --> Mongo[(Cosmos DB for MongoDB vCore)]
    API --> Redis[(Azure Managed Redis)]
    Redis -->|retained SSE projection| Proxy
```

The browser cannot invoke model tools directly. The backend owns the session, selected synthetic
account, voice lease, tool context, and all mutable resources. Search contains product documents
only; account, transaction, transcript, consent, and referral data never enter the Search index.

## Repository Layout

| Path | Purpose |
| --- | --- |
| `apps/artagent/usecases/midmarket_credit_cards/` | Commercial-card domain, agents, data, API, frontend, evaluations, and operator guides |
| `apps/artagent/backend/` | Shared FastAPI and real-time voice runtime required by the agents |
| `src/` and `utils/` | Speech, ACS, Redis, Azure OpenAI, pooling, and telemetry libraries |
| `infra/terraform/` | Complete standalone Azure resource graph |
| `devops/scripts/azd/helpers/` | azd orchestration, data seed, and ACS number helper |
| `tests/` | Domain, security, voice-runtime, and deployment contracts |

## Local Demo

The local simulator exercises the browser workflow with deterministic synthetic events. It does
not place a phone call or use Azure services.

Prerequisites:

- Node.js 24 and npm 10.9.3.
- Python 3.11 and `uv` for backend tests and data validation.

```powershell
Set-Location apps/artagent/usecases/midmarket_credit_cards/frontend
npm ci
npm run demo:local
```

Open `http://localhost:4178`. Run the complete frontend gate with:

```powershell
npm run build
```

From the repository root, validate the packaged synthetic data and focused backend contracts:

```powershell
uv sync --extra dev
uv run python -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli `
  --environment development --dry-run
uv run pytest tests/test_midmarket_domain_models.py tests/test_midmarket_tools.py -q
```

## Azure Deployment

The root `azure.yaml` deploys only this application: one FastAPI Container App, one frontend
Container App, Azure Communication Services, an AI Services account, Azure AI Search, Cosmos DB
for MongoDB vCore, Azure Managed Redis, and supporting identity and registry resources.

Prerequisites:

- Azure CLI, Azure Developer CLI, Terraform, and Docker.
- `az login` and `azd auth login` completed.
- Permission to create resources and role assignments in the subscription.
- Quota for the declared development SKUs and model deployments.
- A Voice Live region: `eastus2`, `southeastasia`, `swedencentral`, or `westus2`.

Provision first without a phone number. Use the staged flow because the postdeploy hook fails
closed until an acquired ACS number is configured.

```powershell
azd auth login
azd env new commercial-cards-dev
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd env set AZURE_LOCATION eastus2
azd env set ACS_DATA_LOCATION "United States"
azd provision
```

Acquire a voice-capable number for the provisioned ACS resource through the Azure portal, or use
the included helper. Phone-number search and purchase are interactive and billable, so Terraform
does not perform them.

```powershell
python -m pip install azure-communication-phonenumbers azure-identity
$AcsEndpoint = azd env get-value ACS_ENDPOINT
python devops/scripts/azd/helpers/acs_phone_number_manager.py `
  --endpoint $AcsEndpoint search --country-code US --phone-number-type TOLL_FREE
```

Review the reservation before running the helper's separate `purchase` command. Then configure
the acquired E.164 number and deploy both services:

```powershell
azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"
azd provision
azd deploy
```

The postdeploy hook waits for backend health, seeds and verifies the synthetic account and product
data, and creates or updates the incoming-call Event Grid subscription.

```powershell
$BackendUrl = azd env get-value BACKEND_CONTAINER_APP_URL
$FrontendUrl = azd env get-value FRONTEND_CONTAINER_APP_URL
Invoke-WebRequest "$BackendUrl/api/v1/health"
Write-Output $FrontendUrl
```

See [DEPLOYMENT.md](apps/artagent/usecases/midmarket_credit_cards/DEPLOYMENT.md) for validation,
rollback, and cleanup details. Azure resources incur charges until removed with `azd down`.

## Data and Safety

- All committed account and product records are hand-authored synthetic fixtures.
- Product recommendations are deterministic over retrieved catalog facts and stated needs.
- The system never claims approval, pre-approval, eligibility, or guaranteed savings.
- Referral creation requires exact, one-use consent and produces no binding application.
- The POC identity mode is intended only for controlled demonstrations, not production exposure.

The field-level ownership rules are in
[DATA_DICTIONARY.md](apps/artagent/usecases/midmarket_credit_cards/DATA_DICTIONARY.md), and the
demo scripts are in
[DEMO_RUNBOOK.md](apps/artagent/usecases/midmarket_credit_cards/DEMO_RUNBOOK.md).

## License and Origin

This project was extracted from the Real-Time Voice Agent Accelerator and retains its MIT license.
See [LICENSE](LICENSE) for terms and attribution.