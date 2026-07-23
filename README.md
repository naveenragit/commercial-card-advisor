# Commercial Card Advisor

Commercial Card Advisor is a standalone Azure voice and browser proof of concept for synthetic
mid-market commercial-card servicing and grounded product recommendations. A customer can call by
phone or use the web experience while two specialized agents handle the conversation and an
operator follows the evidence-backed account and product timeline.

This repository is a proof of concept. It is not a card application, credit decision,
underwriting system, approval, or product offer. It contains no real customer, company, account,
or product data.

## Experience

- Real phone audio through Azure Communication Services and Azure Voice Live, using BYOM to reach
  the `gpt-realtime-2.1` deployment in Azure AI Foundry.
- Two YAML-defined agents for account service and product advice.
- A React operator workspace with retained transcript, tool, account, and recommendation events.
- Five synthetic account profiles, 30 synthetic transactions, six fee examples, and 20 fictional
  products.
- Grounded product retrieval through Azure AI Search.
- Explicit-consent, non-binding referral creation.
- A deterministic local simulator that requires no Azure resources.

## Architecture

The phone and web experiences converge on the same FastAPI voice backend. The backend owns the
conversation, agent orchestration, tool execution, session state, and access to account and product
data.

```mermaid
flowchart TB
  Customer[Customer]

  subgraph Channels[Customer channels]
    Phone[Customer Phone<br/>PSTN / mobile call]
    Web[Web Experience<br/>React session workspace]
  end

  ACS[Azure Communication Services<br/>Call control + audio WebSocket]
  Backend[Voice Backend<br/>FastAPI + agent framework<br/>Voice Live orchestration, tools, and data access]
  VoiceLive[Azure Voice Live<br/>Managed realtime speech service]
  Cascade[Speech Cascade alternate mode<br/>Azure Speech STT and TTS]

  subgraph Foundry[Azure AI Foundry account]
    Realtime[gpt-realtime-2.1<br/>Realtime voice model]
    Chat[gpt-4o<br/>Cascade chat model]
    Embed[text-embedding-3-large<br/>Embeddings]
  end

  subgraph Connections[Direct backend connections]
    Redis[(Azure Managed Redis<br/>Session, account reference, and conversation state)]
    Mongo[(Azure Cosmos DB for MongoDB vCore<br/>Customers, cards, transactions, fees, and referrals)]
    Search[(Azure AI Search<br/>Commercial-card product catalog)]
  end

  Customer -->|uses| Phone
  Customer -->|uses| Web
  Phone -->|phone call| ACS
  ACS -->|live audio| Backend
  Web -->|session API + live events| Backend
  Backend -->|primary voice path| VoiceLive
  Backend -.->|fallback path| Cascade
  VoiceLive -->|BYOM: gpt-realtime-2.1| Realtime
  Cascade -->|reasoning| Chat
  Backend --> Redis
  Backend --> Mongo
  Backend --> Search
  Embed -->|indexes catalog| Search
```

The Voice Live connection uses the `byom-azure-openai-realtime` profile. Voice Live owns the
realtime speech session while the `gpt-realtime-2.1` deployment remains hosted in Azure AI
Foundry. Speech Cascade is an alternate orchestration mode, not automatic failover.

The browser cannot invoke model tools directly. The backend owns the selected synthetic account,
voice lease, tool context, and all mutable resources. Customer account records are stored in Azure
Cosmos DB for MongoDB vCore; Azure Managed Redis holds only active session state and the account
reference.
Product information is stored in Azure AI Search. Customer account, transaction, transcript,
consent, and referral data never enter the product search index.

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

## Project Origin and Attribution

This implementation was developed by referencing and adapting selected architecture patterns,
shared voice-agent runtime artifacts, and deployment conventions from the Real-Time Voice Agent
Accelerator [Azure-Samples Real-Time Voice Agent Accelerator](https://github.com/Azure-Samples/art-voice-agent-accelerator) . The commercial-card domain model, synthetic datasets, specialized agents, product
recommendation workflow, operator experience, infrastructure composition, and related tests were
created specifically for Commercial Card Advisor.

The referenced accelerator artifacts remain subject to their MIT license and attribution. This
repository is also distributed under the MIT license; see [LICENSE](LICENSE) for the applicable
terms and notices.
