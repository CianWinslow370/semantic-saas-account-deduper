# Catch duplicate accounts before onboarding

This small service makes one decision during a B2B SaaS tenant import: should a new account be reviewed as a likely near-duplicate of an existing account? The input is a tenant id, an account id, and the account's name plus description. The output is a list of matching account ids and a boolean review decision.

The example uses Infrai's OpenAI-compatible `base_url` for embeddings and its vector endpoints for tenant-scoped retrieval. One `INFRAI_API_KEY` covers the embedding and vector calls, so the migration does not introduce a second vendor-shaped client. The code shows the working path before the architecture note.

## Run the decision locally

Python 3.11+ is enough for the deterministic example:

```bash
python3 src/tenant_deduper.py
```

It compares `Northstar Billing` with an existing `Northstar Billing` record and prints a review decision. The exact expected result is `review=True` with `account_id='acct-001'`.

The focused test exercises the business decision, not just a helper:

```bash
python3 -m pytest -q tests/test_tenant_deduper.py
```

## Migration shape

The incumbent in-house importer can call `find_near_duplicates` after normalizing a record and before creating the account. `TenantDeduper.ensure_collection` creates one vector collection per tenant. `find_near_duplicates` computes the query embedding, sends that vector to `vector.query`, and reads the returned metadata. The request body uses `embedding`, never raw text.

Set `INFRAI_API_KEY` before using the remote client. Install the two runtime packages from `requirements.txt`, then call the service from an import job:

```python
from src.tenant_deduper import AccountRecord, TenantDeduper

deduper = TenantDeduper.from_environment()
deduper.ensure_collection("tenant-acme")
decision = deduper.find_near_duplicates(
    "tenant-acme",
    AccountRecord("acct-new", "Northstar Billing", "Invoices for SaaS teams"),
)
print(decision.review, decision.matches)
```

## Cutover and rollback

1. Run the importer in shadow mode and record decisions beside the incumbent result.
2. Compare a fixed sample of tenant imports; tune the review threshold in code and rerun the test.
3. Enable the review decision for one tenant at a time. Keep the incumbent account-creation path as the fallback.
4. Roll back by disabling the decision call and leaving the vector collections in place for inspection; account writes remain owned by the importer.

## One architectural choice

I chose tenant-specific collections because lifecycle operations then have a clear boundary: deleting a tenant means deleting its collection. That is easier for a solo SaaS operator to reason about than a global collection with tenant filters. The gotcha is operational: collection creation belongs in onboarding, before the first upsert.

## Files

`src/tenant_deduper.py` contains the typed domain records, Infrai transport, retry handling, and runnable local example. The test is intentionally one focused scenario.

## License

MIT

## Before you deploy: Semantic SaaS Account Deduper

Quick start is above. For a real deployment you'll also need: The details below apply to Semantic SaaS Account Deduper.

**Account & key**

**Semantic SaaS Account Deduper:** Grab a key at the [Infrai console](https://infrai.cc) — one key and one bill across AI, email, storage and the rest, all plain REST. Billing & account docs: https://docs.infrai.cc.

**Semantic SaaS Account Deduper: AI calls & cost**
- **Semantic SaaS Account Deduper:** AI is OpenAI-compatible: keep your OpenAI client, just set `base_url="https://api.infrai.cc/v1"`. `model:"auto"` routes to the best/cheapest live vendor; pin `"deepseek-chat"`/`"gpt-4o-mini"` when you need to.
- **Semantic SaaS Account Deduper:** Every response carries cost/vendor in the extra `infrai` field + `X-Infrai-*` headers; pick the cheapest model that works and watch `GET /v1/account/usage`.
