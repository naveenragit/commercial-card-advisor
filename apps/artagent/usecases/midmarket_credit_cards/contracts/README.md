# Commercial Card Domain Contracts

The Python models in `backend/domain/models.py` are the server-side source of truth. The strict
Zod schemas in `frontend/src/types/domain.ts` mirror their camel-case wire format. Both runtimes
validate `fixtures.json`; unsupported schema versions, unknown fields, numeric money values, and
unreconciled account totals fail validation.

`projectionEvents` is the ordered retained-event fixture. It uses canonical AG-UI lifecycle,
message, tool-call, RFC 6902 `STATE_DELTA`, and versioned `CUSTOM` payloads inside the owner-bound
projection envelope. A tool is not complete at `TOOL_CALL_END`; completion follows only after its
matching `TOOL_CALL_RESULT`. Redis replay records only event type, event counts, lag seconds, and
gap counts in telemetry. Projection payloads, owner fields, session IDs, and resource IDs are not
metric attributes.

The curated sources in `../data/` are synthetic POC data. `manifest.json` records their provenance,
record counts, and SHA-256 file hashes. `backend/domain/datasets.py` verifies the manifest before
parsing records and rejects owner fields in the product source, realistic contact markers,
production-export markers, duplicate IDs, and unresolved catalog references.

Run the focused checks from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_midmarket_domain_models.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_midmarket_projection.py tests/test_midmarket_projection_lifecycle.py tests/test_midmarket_projection_publisher.py tests/test_midmarket_session_api.py -q
```

Run the cross-language contract check with Node 24 from `frontend/`:

```powershell
npm run test:contracts
```

Money is always an exact decimal string. Product records are fictional catalog data only; account,
company, session, transcript, consent, and referral fields must never enter the Search source.