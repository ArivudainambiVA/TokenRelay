# TokenRelay architecture

## Request path

```
client
  -> FastAPI            auth (virtual key), tenant lookup, rate limit, model allowlist
  -> budget check       token and dollar budget, reserved before the call
  -> PII redaction      emails, SSNs, API keys
  -> exact cache        Redis, key = hash(tenant, model, normalized messages, params)
  -> semantic cache     embeddings + similarity threshold (optional)
  -> router             model -> ordered provider chain
  -> resilience         retry (backoff + jitter), circuit breaker per provider
  -> provider adapter   OpenAI | Anthropic | Gemini | Ollama | vLLM
  -> normalizer         provider response -> canonical OpenAI shape
  -> telemetry          TTFT, tokens/sec, cache hit, cost -> OpenTelemetry
  -> client
```

## Components

| Component | Location | Responsibility |
|---|---|---|
| API | `main.py`, `api/` | HTTP surface, SSE streaming |
| Schemas | `schemas.py` | Canonical request and response models |
| Providers | `providers/` | One adapter per provider, all implementing `ChatProvider` |
| Resilience | `resilience/` | Retry policy, circuit breaker, fallback chain, retry budget |
| Cache | `cache/` | Exact (Redis) and semantic (embeddings) layers |
| Governance | `governance/` | Tenants, virtual keys, budgets, rate limits, allowlists |
| Guardrails | `guardrails/` | PII detection and redaction |
| Telemetry | `telemetry/` | OpenTelemetry metrics and spans, cost calculation |

## Data stores

- **PostgreSQL:** tenants, hashed virtual keys, budgets, usage ledger.
- **Redis:** exact-match cache, rate-limit windows, circuit breaker state.

## Hot-path rules

- No blocking calls on the request path. Use async I/O everywhere.
- The cache-miss path must add under 10 ms p95 over the mock provider's latency.
- Budget reservation happens before the provider call and is reconciled with actual usage afterwards.
- Streaming fallback is allowed only before the first chunk reaches the client.