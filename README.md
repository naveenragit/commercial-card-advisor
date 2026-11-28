# Commercial Card Advisor

Commercial Card Advisor is a **customer support agent demo for commercial credit cards**. The agent reads account information from a database, addresses customer concerns, and updates account data when needed, such as applying a fee credit. It uses **vector search** to find relevant credit card products, then talks customers through features, fees, rewards, and trade-offs to recommend the best fit for their spending and usage needs.

All accounts, transactions, and products are fictional. Account updates apply to the demo session without overwriting the original demo records.

The demo shows how an AI agent can connect **answering questions, taking action, and making personalized recommendations** in one support conversation. An unexpected fee becomes an opportunity to explain an account charge, resolve the concern with a supported update, and compare cards that could better serve the customer's future needs. Recommendations draw on both account activity and what the customer says matters, and change as the customer clarifies their priorities.

Start a session in the browser and select **Call phone**. Azure Communication Services calls your phone so you can take the role of a fictional commercial cardholder.

The phone carries the conversation; the browser shows the work. As you speak, you can see which agent is responding, which tools it calls, what it learned from the account, and what changed.

## Follow One Call

Take the role of Priya Shah at Lantern Peak. Her company booked a **$2,840 flight to London**, and an unfamiliar charge appeared on the card.

1. **"Why did we pay $85.20 on the London flight?"** The account representative calls the lookup tool, which fills the browser's account snapshot with Priya's card, transactions, and fees. It finds the flight and explains the charge: 3% of $2,840 is $85.20.
2. **"Please credit that fee."** The representative calls the fee-credit tool and waits for it to succeed before confirming. In the browser, the fee changes from `posted` to `credited`. The balance falls by $85.20 and available credit rises by the same amount.
3. **"Which card would help us avoid that fee on future trips?"** The representative hands the conversation to the product advisor. The advisor searches the catalog and compares terms. In Priya's example, **Horizon Business Travel** leads: it charges no foreign transaction fee and rewards eligible airfare and hotel spending.
4. **"Actually, client dinners matter more to us than lounge access."** That changes the ranking. **Table & Vine Dining Rewards** moves ahead because it rewards dining and still has no foreign transaction fee. The advisor can also explain its limit: the higher dining rewards have an annual cap.

The credit changes Priya's account for this demo session. The recommendation addresses *future* purchases: it doesn't switch her card or apply for credit. She can request a non-binding follow-up, but that requires separate, explicit consent.

## Deployment Guide

Deploy the backend and operator console to Azure Container Apps using Azure Developer CLI (`azd`) and Terraform. These steps are for a **new environment**; see the [full deployment guide](apps/artagent/usecases/midmarket_credit_cards/DEPLOYMENT.md) for resource details, required permissions, rollback, and cleanup. Azure resources and phone calls incur charges.

### 1. Prepare Your Environment

- Install Azure CLI, Azure Developer CLI, and Terraform. The deployment hooks also require a working Bash environment; on Windows, ensure Bash is available to `azd` through WSL.
- Use an Azure subscription where you can create resources and role assignments.
- Before deploying the application, ensure the configured Azure Voice Live endpoint has access to a model deployment named `gpt-realtime-2.1` with the required BYOM identity permissions. Terraform does not create this model deployment; see the full deployment guide for the endpoint and cross-resource requirements.

### 2. Provision Azure Resources

Run from the repository root, replacing the subscription placeholder with your subscription ID:

```powershell
az login
azd auth login
azd env new commercial-cards-dev
azd env set AZURE_SUBSCRIPTION_ID "<subscription-id>"
azd env set AZURE_LOCATION eastus2
azd env set ACS_DATA_LOCATION "United States"
azd provision
```

### 3. Configure Calling and Deploy

Acquire a voice-capable phone number for the newly created Azure Communication Services resource in the Azure portal. Review pricing before purchase, then set the acquired number in E.164 format:

```powershell
azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"
azd provision
azd deploy
```

The postdeploy hook configures the phone number, checks backend health, seeds and verifies five fictional accounts and twenty card products, and registers the incoming-call Event Grid subscription.

For later code-only updates, select the existing `azd` environment and deploy only the changed service with `azd deploy rtaudio-server` or `azd deploy midmarket-cards`. Do not reprovision infrastructure for code-only changes.

### 4. Verify the Deployment

```powershell
$BackendUrl = azd env get-value BACKEND_CONTAINER_APP_URL
$FrontendUrl = azd env get-value FRONTEND_CONTAINER_APP_URL
Invoke-WebRequest "$BackendUrl/api/v1/health"
Invoke-WebRequest "$FrontendUrl/healthz"
$FrontendUrl
```

Both health endpoints should return HTTP 200. Open the displayed frontend URL, select a fictional account, and start a session. Enter a 10-digit US phone number you control (the console supplies `+1`), select **Call phone**, and answer. Confirm two-way audio, account lookup, a fee credit, and product recommendations in the browser timeline. The [presenter's runbook](apps/artagent/usecases/midmarket_credit_cards/DEMO_RUNBOOK.md) provides prompts for all five accounts.

## How It Works

```mermaid
flowchart LR
    Console[Browser console] -->|Start call| Backend[FastAPI backend]
    Backend -->|Call control| ACS[Azure Communication Services]
    Phone[Caller's phone] <-->|Phone call| ACS
    ACS <-->|Call audio| Backend
    Backend <-->|Realtime conversation| Voice[Azure Voice Live]
    Backend <-->|Account and transaction lookup| Accounts[(Azure Cosmos DB for MongoDB vCore)]
    Backend <-->|Product search| Catalog[(Azure AI Search)]
    Backend <-->|Session state| State[(Azure Managed Redis)]
    Backend -->|Transcript and tool events| Console
```

The FastAPI backend runs the tools for both agents. The account lookup uses the account selected for the session, not a name or number the caller dictates. A fee credit changes the session's view of that account without overwriting the original demo records.

For recommendations, the backend combines the caller's stated needs with spending categories from recent transactions. Azure AI Search retrieves candidates from a catalog of **20 fictional cards**. Ranking code then uses those cards' terms to compare fit, so the agent can explain both a benefit and a limitation. The search index contains product facts, not account records or transcripts.

## Explore the Project

| Start here | What you'll find |
| --- | --- |
| [Commercial card use case](apps/artagent/usecases/midmarket_credit_cards/) | The two agents, their tools, the synthetic data, and the operator console. |
| [Voice backend](apps/artagent/backend/) | Call handling, realtime audio, and the runtime that connects agents to tools. |
| [Data dictionary](apps/artagent/usecases/midmarket_credit_cards/DATA_DICTIONARY.md) | The account, transaction, fee, and product fields behind the demo. |
| [Fee-credit test](tests/test_midmarket_fee_credits.py) and [recommendation tests](tests/test_midmarket_live_recommendations.py) | Executable examples of how a credit affects the balance and how conversation and spending shape a recommendation. |

This proof of concept uses a demo identity for controlled presentations. It does not authenticate real cardholders, submit credit applications, decide eligibility, or offer financial products.

## Attribution

Commercial Card Advisor adapts voice runtime and deployment components from the [Azure-Samples Real-Time Voice Agent Accelerator](https://github.com/Azure-Samples/art-voice-agent-accelerator). The commercial-card agents, data, tools, and operator experience are specific to this project. Both projects use the MIT license; see [LICENSE](LICENSE) for terms and notices.
