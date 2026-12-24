# ADR 0005: Governance storage and the usage ledger

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

The tables for tenants, keys, budgets, and usage existed, but the gateway did not use them. Local development must still work without a database.

## Decision

1. `STORAGE_BACKEND` selects the adapters. `memory` (the default) reads keys from `VIRTUAL_KEYS_JSON` and persists nothing. `postgres` uses the database for keys, allowlists, budgets, and the ledger, and always requires a key.
2. Keys are looked up by SHA-256 hash on every request, without a cache, so a deleted key stops working at once.
3. A budget reservation is one `UPDATE` whose `WHERE` clause checks both limits. PostgreSQL locks the row, so concurrent requests cannot reserve the same budget twice. Reconciling is also one `UPDATE`, which adds the difference.
4. Every request that passes authentication, rate limiting, and the budget check writes one ledger row, with a `status`: `completed`, `cache_hit`, `failed`, or `cancelled` (the client disconnected mid-stream). `cost` is null when the model has no price. `estimated` marks token counts that did not come from a provider.
5. Before the provider call, a storage failure returns 503. After the call, it is logged and the caller still gets the response.

## Alternatives considered

- **Read the budget, then write it:** two concurrent requests can both pass the check.
- **Budgets in Redis:** faster, but it needs a second source of truth and a sync job.
- **Cache keys in process:** saves one query per request, but delays revocation.

## Consequences

- The `postgres` mode adds about four short transactions to each request. Their latency has not been measured.
- Only the estimated prompt tokens are reserved. Concurrent requests can therefore exceed the limit by the size of their completions; later requests are then refused.
- A cache hit is charged to the budget like the original response, as before. Its ledger row carries the same cost with status `cache_hit`, so exclude those rows to get provider spend.
- If the process stops between the call and the settlement, the reservation stays and the ledger row is missing.
