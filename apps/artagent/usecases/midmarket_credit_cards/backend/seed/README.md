# Mid-Market Cards Seed Workflow

This package owns the data-plane lifecycle for the synthetic account fixtures and fictional
product catalog. It uses Microsoft Entra ID for MongoDB vCore, Azure AI Search, and Azure OpenAI.
Native Mongo credentials and Search keys are rejected or unsupported.

## Modes

Validate the committed manifest, environment allowlist, counts, and fingerprints without Azure:

```bash
python -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli \
  --environment development \
  --dry-run
```

Live seed is the default mode. Supply the credential-free `MONGODB-OIDC` URI and the non-secret
deployment outputs:

```bash
python -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli \
  --environment development \
  --mongo-uri "$AZURE_COSMOS_CONNECTION_STRING" \
  --database-name "$AZURE_COSMOS_DATABASE_NAME" \
  --search-endpoint "$MIDMARKET_CARDS_SEARCH_ENDPOINT" \
  --openai-endpoint "$AZURE_OPENAI_ENDPOINT" \
  --embedding-deployment "$MIDMARKET_CARDS_EMBEDDING_DEPLOYMENT"
```

Add `--verify-only` to check schema, Mongo indexes, manifest-scoped counts, and one filtered hybrid
query without writing. Cleanup is a dry run unless both the manifest version and explicit
confirmation are supplied:

```bash
python -m apps.artagent.usecases.midmarket_credit_cards.backend.seed.cli \
  --environment development \
  --cleanup \
  --dataset-version 1.0.0 \
  --confirm-cleanup \
  ...
```

The command prints only versions, counts, and SHA-256 fingerprints. It never prints records,
identifiers, company names, credentials, Search keys, connection strings, or embeddings. An
incompatible physical Search index fails with versioned-index migration guidance instead of being
modified in place.

The vertical deployment controller runs live seed and a separate `--verify-only` stage after
provisioning only when `MIDMARKET_CARDS_REGISTERED=true`. It retries transient role-propagation
failures and exits nonzero if required seeding or verification does not complete. See
`apps/artagent/usecases/midmarket_credit_cards/DEPLOYMENT.md` for staged deployment, exposure,
rollback, and targeted cleanup commands.