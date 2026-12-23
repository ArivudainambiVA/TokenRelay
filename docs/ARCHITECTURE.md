# TokenRelay architecture

## Layers

Dependencies point downward. A layer may import from the layers below it, never from above. The rules are enforced by import-linter (`uv run lint-imports`), so a violation fails the build.

| Layer | Package | Contains | May import |
|---|---|---|---|
| API | `api/` | FastAPI app factory, routes, auth dependency, error mapping, SSE | service, config, core |
| Service | `service/` | Chat pipeline: guard, cache, route, resilience, provider, telemetry | capabilities, core |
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
| Exact cache | `cache/` | redis-py (async) | |
| Semantic cache | `cache/` | sentence-transformers (optional extra), Qdrant or in-process numpy | Qdrant is Apache-2.0 |
| Rate limits | `governance/` | Redis, with a Lua script | |
| Tenants, keys, budgets | `governance/`, `storage/` | SQLAlchemy 2, asyncpg, Alembic | |
| PII redaction | `guardrails/` | regex; Presidio as an optional later upgrade | |
| Token counting | `service/` | tiktoken | For local models the count is an estimate |
| Telemetry | `telemetry/` | OpenTelemetry SDK, Prometheus, Grafana | |
| Load tests | `bench/` | Locust | |
| Test double | `tests/` | a mock provider with latency and error injection | Used for every resilience test |

## Request path

```
client
  -> api          virtual key, rate limit, model allowlist
  -> service      budget reservation
  -> guardrails   PII redaction
  -> cache        exact (Redis), then semantic (optional)
  -> service      route: model -> ordered provider chain
  -> resilience   retry with backoff and jitter; circuit breaker per provider
  -> providers    protocol adapter + auth strategy
  -> service      normalize response, reconcile budget
  -> telemetry    TTFT, tokens/sec, cache hit, cost
  -> client
```

## Providers: how new connections are added

| What you add | Where | Code needed |
|---|---|---|
| Another endpoint that speaks the OpenAI API | `config/providers.yaml` | None |
| A new auth type (for example, a custom header) | `providers/auth/<name>.py`, implementing the auth strategy interface | One class |
| A new API format (for example, Anthropic Messages) | `providers/<name>.py`, implementing `ChatProvider` | One adapter |

Every provider is wired into the rest of the system through `ChatProvider`, so resilience, caching, and telemetry apply to all of them the same way.

## Data stores

- **PostgreSQL:** tenants, hashed virtual keys, budgets, usage ledger.
- **Redis:** exact-match cache, rate-limit windows, circuit breaker state.

## Hot-path rules

- No blocking calls on the request path. Use async I/O everywhere.
- The cache-miss path must add under 10 ms p95 over the mock provider's latency.
- Budget reservation happens before the provider call and is reconciled with actual usage afterwards.
- Streaming fallback is allowed only before the first chunk reaches the client.