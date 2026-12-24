# TokenRelay architecture

## Layers

Dependencies point downward. A layer may import from the layers below it, never from above. The rules are enforced by import-linter (`uv run lint-imports`), so a violation fails the build.

| Layer | Package | Contains | May import |
|---|---|---|---|
| API | `api/` | FastAPI app factory, routes, auth dependency, error mapping, SSE | service, config, core |
| Service | `service/` | Chat pipeline: guard, cache, route, resilience, provider, telemetry. Budget and usage accounting | capabilities, core |
| Capabilities | `providers/`, `resilience/`, `cache/`, `governance/`, `guardrails/`, `telemetry/`, `storage/` | One concern each, behind a port | core, and the third-party libraries for that concern |
| Core | `core/` | Canonical schemas, errors, ports (Protocols) | nothing internal |
| Composition root | `config/`, `main.py` | Settings, and wiring of adapters into ports | everything (the only place that does this) |

### Contracts checked by import-linter

1. `core` imports nothing else from TokenRelay.
2. Capability packages never import `api`, `service`, or `config`.
3. `cache`, `governance`, and `guardrails` are independent of each other. They meet only in `service`.

## Components and libraries

| Component | Location | Library (open source) | Notes |
|---|---|---|---|
| HTTP API | `api/` | FastAPI, Uvicorn | |
| Config | `config/` | pydantic-settings | Secrets are referenced by env var name |
| Provider registry | `providers/registry.py` | PyYAML or tomllib | Builds providers from `config/providers.yaml` |
| Provider protocol adapters | `providers/` | httpx | `openai_compatible` covers Ollama, vLLM, llama.cpp, LM Studio |
| Auth strategies | `providers/auth/` | httpx | OAuth2 client credentials is implemented with httpx, no extra library |
| Retry | `resilience/` | tenacity | Retry-storm guard is custom code |
| Circuit breaker | `resilience/` | custom | A small state machine, so the logic is visible |
| Exact cache | `cache/` | redis-py (async) | In process when `REDIS_URL=memory://` |
| Semantic cache | `cache/` | none (standard library) | Off by default, enabled per route. Fuzzy only on the final user message (ADR 0003) |
| Rate limits | `governance/` | Redis, with a Lua script | In process when `REDIS_URL=memory://` |
| Tenants, keys, budgets, ledger | `governance/`, `storage/` | SQLAlchemy 2, asyncpg, Alembic | `STORAGE_BACKEND` selects in-memory or PostgreSQL adapters (ADR 0005) |
| PII redaction | `guardrails/` | regex; Presidio as an optional later upgrade | Reversible, with a mapping per request (ADR 0004) |
| Token counting | `service/` | tiktoken | For local models the count is an estimate |
| Telemetry | `telemetry/` | OpenTelemetry SDK | Traces over OTLP/HTTP when an endpoint is set (ADR 0006). Counters as JSON at `/metrics` |
| Load tests | `bench/` | Locust | |
| Test double | `tests/` | a mock provider with latency and error injection | Used for every resilience test |

## Request path

```
client
  -> api          virtual key, rate limit, model allowlist
  -> service      budget reservation
  -> guardrails   PII replaced by numbered placeholders
  -> cache        exact (Redis), then semantic (only on routes that enable it)
  -> service      route: model -> ordered provider chain
  -> resilience   retry with backoff and jitter; circuit breaker per provider
  -> providers    protocol adapter + auth strategy
  -> cache        store the response, still with placeholders
  -> guardrails   restore the original values for this caller
  -> service      reconcile budget, write usage ledger
  -> client
```

Streams skip both caches. Each request is one trace span that records the model, provider, token counts, and cache hit, but no prompt text.

## Providers: how new connections are added

| What you add | Where | Code needed |
|---|---|---|
| Another endpoint that speaks the OpenAI API | `config/providers.yaml` | None |
| A new auth type (for example, a custom header) | `providers/auth/<name>.py`, implementing the auth strategy interface | One class |
| A new API format (for example, Anthropic Messages) | `providers/<name>.py`, implementing `ChatProvider` | One adapter |

Every provider is wired into the rest of the system through `ChatProvider`, so resilience, caching, and telemetry apply to all of them the same way.

## Data stores

- **PostgreSQL** (with `STORAGE_BACKEND=postgres`): tenants, hashed virtual keys, budgets, usage ledger.
- **Redis:** exact-match cache, rate-limit windows.
- **Process memory:** circuit breaker state, retry budget, semantic cache. Each worker has its own copy.

## Hot-path rules

- No blocking calls on the request path. Use async I/O everywhere.
- The cache-miss path must add under 10 ms p95 over the mock provider's latency.
- Budget reservation happens before the provider call and is reconciled with actual usage afterwards.
- Streaming fallback is allowed only before the first chunk reaches the client.