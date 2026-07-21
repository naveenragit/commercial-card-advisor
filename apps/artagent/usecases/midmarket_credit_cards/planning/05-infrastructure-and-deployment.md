# Infrastructure and Deployment Plan

> Historical note: this document describes the original integration into the full Real-Time Voice
> Agent Accelerator. The standalone repository now owns its complete active deployment in the
> root `infra/terraform/` directory and uses the root `azure.yaml` workflow.

## 1. Infrastructure Boundary

Put use-case Terraform in `infra/terraform/` inside the vertical package. The active root at the
repository's `infra/terraform/` invokes it with a relative module source and passes existing
resource IDs, identities, endpoints, tags, and naming inputs. The use-case module defines no
provider configuration or backend and creates no resource group.

In the original accelerator integration, the shared root remained authoritative for infrastructure
and outputs and used one vertical-specific Terraform entry point outside the package.

## 2. Resources

### New resources

- Azure AI Search service, Basic SKU, in the existing resource group and primary region.
- Search RBAC assignments for backend runtime and deployer/seed operations.
- One Container App for the React bundle and Express CopilotKit runtime.
- App Configuration keys and azd outputs required by backend and frontend.

### Reused resources

- Existing Cosmos DB for MongoDB vCore cluster and `audioagentdb` database.
- Existing Foundry account and `text-embedding-3-large` deployment after an environment preflight;
  staging must add or explicitly map a compatible deployment before Search provisioning.
- Existing backend and frontend user-assigned identities.
- Existing Container Apps environment, registry, Log Analytics, Application Insights, Redis,
  Key Vault, and App Configuration.

Mongo collections and Search index documents are data-plane assets created by the seed command,
not separate Terraform resources.

## 3. Search Service

Create an `azurerm_search_service` with:

- Name derived from the root token and Azure naming limits.
- `sku = "basic"`, one replica, and one partition for POC cost control.
- Public network access enabled for the POC.
- Semantic Search disabled or free mode unless the optional feature is explicitly enabled.
- Local authentication disabled after verifying all SDK and seed paths use Microsoft Entra ID.
- Shared root tags and diagnostic telemetry supported by the existing monitoring pattern.

RBAC at Search service scope:

| Principal | Role | Purpose |
| --- | --- | --- |
| Backend user-assigned identity | Search Index Data Reader | Runtime hybrid queries |
| Deployer principal | Search Service Contributor | Create/update index schema |
| Deployer principal | Search Index Data Contributor | Upload/delete seed documents |

The frontend identity receives no Search role. The backend must not receive index contributor
rights. Allow for role propagation delay in the seed script with bounded retry.

## 4. Frontend Container App

Create a Container App in the existing environment with:

- Bounded name `mmcards-${resource_token}` and azd service tag `midmarket-cards`; Terraform
  validates the final name against Container Apps' 32-character limit.
- Existing registry and frontend user-assigned identity for image pull and App Configuration.
- External ingress on port 8080 with one minimum and two maximum replicas for the POC.
- Health/readiness probes against the Express server.
- Bootstrap environment only: App Configuration endpoint/label, managed identity client ID,
  Application Insights connection string, backend internal/external origin, and port.
- Image ignored by Terraform because azd deploy owns revisions, matching existing services.
- Sticky sessions only if the Phase 0 spike proves the runtime or SSE implementation requires
  affinity; Redis replay remains the correctness mechanism.
- Required EasyAuth/bearer authentication, exact allowed origins, and no anonymous production
  route other than health/readiness.

The browser uses this service as a same-origin reverse proxy. Direct browser ingress to the backend
is disabled for this use case. Backend CORS uses exact deployed origins with credentials only when
required; `*` is forbidden. The proxy validates WebSocket `Origin`, enforces CSRF on
cookie-authenticated mutations, obtains a backend-audience managed-identity token, and forwards
authorized user/session claims through a signed short-lived capability.

## 5. Root Integration

The root module passes:

- Resource group name, location, environment, resource token, and common tags.
- Container Apps environment ID and registry endpoint.
- Frontend identity ID/client/principal IDs and backend principal ID.
- App Configuration endpoint/label and Application Insights connection string.
- Backend FQDN and Foundry embedding deployment name.

The use-case module returns Search endpoint/name/index name and frontend Container App name/FQDN.
Root outputs use uppercase azd-compatible names:

- `MIDMARKET_CARDS_REGISTERED`
- `MIDMARKET_CARDS_EXPOSED`
- `MIDMARKET_CARDS_SEARCH_ENDPOINT`
- `MIDMARKET_CARDS_SEARCH_INDEX`
- `MIDMARKET_CARDS_FRONTEND_URL`
- `MIDMARKET_CARDS_ACCOUNT_COLLECTION`
- `MIDMARKET_CARDS_REFERRAL_COLLECTION`

No secret Search keys are emitted. The synchronization allowlist explicitly maps every output to
the `midmarket-cards/` App Configuration namespace and environment label, and the backend/frontend
App Configuration providers explicitly map those keys to validated settings. Adding a Terraform
output alone is not configuration integration.

## 6. Application Configuration

Use the established App Configuration provider. Backend keys include Search endpoint/index,
embedding deployment, collection names, score/retrieval settings, registration/exposure, attach
capability settings, and Redis Stream limits/TTL. Frontend/runtime keys include backend origin,
AG-UI agent ID, auth audiences, exact origins, navigation/return URLs, and public display settings.

Configuration precedence follows the repository standard: bootstrap environment variables only
locate App Configuration and establish identity; validated application settings consume all other
values. Do not add Search credentials to Key Vault because runtime and seed use Entra ID.

## 7. Dependency and Build Changes

- Add `azure-search-documents` to the Python project dependency list with a compatible bounded
  version.
- Build the use-case frontend from its own lockfile and multi-stage Dockerfile.
- Add an `azure.yaml` service named `midmarket-cards` pointing at the use-case frontend directory.
- Extend the provisioning workflow with a retryable use-case seed stage when registered and a
  separate postdeploy smoke stage when exposed.
- Add the use-case frontend URL to the existing app's navigation configuration.

No new Python package is introduced when an existing Azure SDK, Pydantic, HTTP client, retry, or
telemetry dependency already supplies the capability.

## 8. Seed and Deployment Flow

```mermaid
flowchart LR
  Preflight[Environment/model/name preflight] --> Provision[azd provision]
  Provision --> Search[Search service and RBAC]
    Provision --> Frontend[Frontend Container App]
  Search --> Sync[Explicit App Configuration mapping]
  Sync --> Seed[Retryable idempotent seed]
    Seed --> Collections[Create Mongo collections and indexes]
    Seed --> Index[Create/validate Search index]
    Index --> Documents[Embed and upload products]
    Collections --> Accounts[Upsert synthetic accounts]
  Documents --> DataVerify[Data-plane verification]
  Accounts --> DataVerify
  DataVerify --> Deploy[azd deploy services]
  Deploy --> ServiceSmoke[Authenticated postdeploy smoke]
  ServiceSmoke --> Expose[Expose navigation and new sessions]
```

The seed command accepts `--environment`, `--dry-run`, and `--verify-only`; prints counts and
fingerprints; and exits nonzero on schema, identity, upload, or verification failure. It does not
print records, tokens, connection strings, or embeddings.

For repeatable demos, store a dataset version in Mongo and Search documents. The lean POC uses one
physical index and no automatic prune; schema incompatibility fails with an explicit migration
instruction. The seed path uses the Terraform-created deployer identities and never silently falls
back to native Mongo credentials.

The shared Mongo vCore cluster currently grants the backend identity root on `admin` and permits
broad public firewall access. That is an explicit synthetic-only POC exception, not a
least-privilege implementation. Runtime repositories enforce owner and collection allowlists;
native root credentials remain unavailable to application code; monitoring and deployed negative
tests prove the runtime does not enumerate or mutate other databases/collections. Production or
real-data use is blocked until the role and network boundary are narrowed or a dedicated cluster is
used.

## 9. Validation

Infrastructure implementation runs:

```text
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
terraform plan
```

Provision/seed verification checks Search role access, index count/hybrid query, Mongo account
lookup, owner indexes, and the referral TTL index. Postdeploy smoke checks frontend health,
EasyAuth, exact CORS, CSRF, WebSocket upgrade/origin policy, CopilotKit `/info` and route semantics,
FastAPI AG-UI SSE heartbeat/replay, and a complete synthetic session. The workflow fails if auth is
disabled, origins contain `*`, embedding deployment is absent, direct backend browser access is
possible, or any required hook fails; required commands are never hidden behind `|| true`.

## 10. POC Cost and Cleanup

Keep Search at Basic with one replica/partition and the frontend at minimal replicas. Reuse every
other billable resource. Retain the prior deployable Container App revision/image for rollback and
remove obsolete App Configuration keys explicitly. A dry-run, confirmation-based cleanup command
drops only the two use-case Mongo collections and verifies their removal before shared-cluster
deletion; the operator chooses whether synthetic referral records are preserved for diagnosis.
