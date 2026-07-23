# Standalone Deployment

The repository root is one Azure Developer CLI project. It provisions and deploys only the
Commercial Card Advisor application and its direct dependencies.

## Resource Boundary

Terraform creates:

- one resource group and user-assigned managed identity;
- one Azure Container Registry and Container Apps environment;
- one FastAPI backend Container App and one React/Express frontend Container App;
- one AI Services account for Speech, Azure OpenAI, embeddings, and the Voice Live API;
- one `gpt-4o` deployment for the alternate Speech Cascade mode;
- one `text-embedding-3-large` deployment for product indexing;
- one Azure Communication Services resource and Event Grid system topic;
- one Basic Azure AI Search service;
- one M10 Cosmos DB for MongoDB vCore cluster; and
- one B0 Azure Managed Redis instance.

The `gpt-realtime-2.1` deployment is a Voice Live BYOM prerequisite and is not provisioned by
Terraform. It must exist in the Azure AI Foundry account addressed by `AZURE_VOICELIVE_ENDPOINT`
before the backend starts. Both agents select the `byom-azure-openai-realtime` profile, and the
backend authenticates to Azure services with its managed identity.

This is a single-replica development topology. It does not provision private endpoints, zone
redundancy, production monitoring, backup policy, WAF, or disaster recovery.

## Required Inputs

| azd value | Purpose |
| --- | --- |
| `AZURE_SUBSCRIPTION_ID` | Target Azure subscription |
| `AZURE_LOCATION` | `eastus2`, `southeastasia`, `swedencentral`, or `westus2` |
| `ACS_DATA_LOCATION` | ACS data-residency geography, such as `United States` |
| `ACS_SOURCE_PHONE_NUMBER` | Acquired voice-capable number in E.164 format |

The deployment principal must be allowed to create role assignments. Capacity and service
availability should be checked before provisioning. The Foundry resource that owns the Voice Live
endpoint must contain a deployment named `gpt-realtime-2.1` and have the required Voice Live BYOM
identity permissions. When the model is hosted in another Foundry resource, configure the supported
cross-resource override and RBAC before deployment.

## 1. Provision Infrastructure

Run commands from the repository root:

```powershell
az login
azd auth login
azd env new commercial-cards-dev
azd env set AZURE_SUBSCRIPTION_ID <subscription-id>
azd env set AZURE_LOCATION eastus2
azd env set ACS_DATA_LOCATION "United States"
azd provision
```

The preprovision hook maps azd values to Terraform variables. Provisioning may complete without a
phone number so the operator can acquire a number against the new ACS resource.

## 2. Acquire a Phone Number

Phone-number search and purchase are billable, interactive operations. Use the Azure portal or
the included helper; review the reserved number and pricing before purchase.

```powershell
python -m pip install azure-communication-phonenumbers azure-identity
$AcsEndpoint = azd env get-value ACS_ENDPOINT

python devops/scripts/azd/helpers/acs_phone_number_manager.py `
  --endpoint $AcsEndpoint search `
  --country-code US `
  --phone-number-type TOLL_FREE

python devops/scripts/azd/helpers/acs_phone_number_manager.py `
  --endpoint $AcsEndpoint purchase <search-id> --agree-to-not-resell
```

Set the acquired number and apply it to the backend configuration:

```powershell
azd env set ACS_SOURCE_PHONE_NUMBER "+1XXXXXXXXXX"
azd provision
```

## 3. Deploy and Seed

```powershell
azd deploy
```

The postdeploy hook fails closed when the phone number is missing or malformed. On success it:

1. Applies the number to the backend Container App.
2. Waits for `GET /api/v1/health` to return HTTP 200.
3. Seeds and verifies the five synthetic accounts and twenty fictional products.
4. Creates or updates the incoming-call Event Grid subscription.

Rerunning `azd deploy` is safe. Data seeding and Event Grid registration are idempotent.

## Runtime Contract

The deployed frontend creates `voice_live` sessions and requests `voice_live` for outbound calls.
Terraform sets:

- `AGENT_SCENARIO=midmarket_credit_cards`;
- `ACS_STREAMING_MODE=voice_live`;
- `AZURE_VOICELIVE_MODEL=gpt-realtime-2.1`;
- `USE_DEFAULT_CREDENTIAL=true`; and
- `VOICELIVE_WARMUP_ENABLED=false`.

The two commercial-card agents declare `gpt-realtime-2.1` and
`byom.mode=byom-azure-openai-realtime`. Their alternate Speech Cascade model is `gpt-4o`, matching
the deployment created by Terraform. The application does not automatically fail over from Voice
Live to Speech Cascade.

## Verification

```powershell
$BackendUrl = azd env get-value BACKEND_CONTAINER_APP_URL
$FrontendUrl = azd env get-value FRONTEND_CONTAINER_APP_URL
$ResourceGroup = azd env get-value AZURE_RESOURCE_GROUP
$EventTopic = azd env get-value ACS_EVENTGRID_SYSTEM_TOPIC

Invoke-WebRequest "$BackendUrl/api/v1/health"
Invoke-WebRequest "$FrontendUrl/healthz"
az eventgrid system-topic event-subscription show `
  --name backend-incoming-call-handler `
  --resource-group $ResourceGroup `
  --system-topic-name $EventTopic
```

Complete one real call and verify:

1. The selected synthetic company is preserved when ACS media connects.
2. The representative retrieves account facts before answering account questions.
3. Product search and recommendation events appear in the browser timeline.
4. Voice audio is audible in both directions.
5. A referral cannot be created without exact, one-use consent.

Repository tests and Terraform validation do not replace this deployed call check.

## Rollback

- Redeploy a known-good commit with `azd deploy`.
- For a frontend-only regression, deploy `azd deploy midmarket-cards`.
- For a backend-only regression, deploy `azd deploy rtaudio-server`.
- Keep `MIDMARKET_CARDS_POC_IDENTITY_ENABLED` limited to controlled demonstration environments.
- Do not switch the frontend to Speech Cascade unless the agents and Terraform deployment IDs
  remain aligned.

## Cleanup

```powershell
azd down
```

Review soft-deleted AI resources and the ACS phone-number lease after teardown. Releasing a leased
number is a separate billable-resource action and is not automated by Terraform.