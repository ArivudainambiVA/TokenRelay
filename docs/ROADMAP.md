# TokenRelay roadmap

Work top to bottom. Tick an item only when its tests pass and `uv run lint-imports` is clean.

## M0: Scaffold

- [x] Project layout, `pyproject.toml`, Dockerfile, docker-compose, health endpoint
- [x] Layered package structure (API, service, capabilities, core, composition root)
- [x] Import contracts checked by import-linter
- [x] Core schemas, error types, and ports, with tests

## M1: Unified API and provider registry

- [x] Complete the canonical schemas: content parts, tool fields, streaming chunks
- [x] Settings from environment variables and `config/providers.yaml`
- [x] Provider registry: build providers from config, validate on startup
- [x] Auth strategies: `none`, `api_key_header`, `bearer`, `oauth2_client_credentials` (token cached and refreshed before expiry)
- [x] `openai_compatible` protocol adapter, non-streaming. Covers Ollama, vLLM, llama.cpp, and LM Studio.
- [x] Mock provider with configurable latency and error injection. Used by all tests.
- [x] `POST /v1/chat/completions` non-streaming, end to end
- [x] SSE streaming passthrough
- [ ] Ollama end to end on Windows (CPU). Install Ollama and pull one small model first.
- [x] Token counts: label them as estimates for local models

## M2: Resilience

- [x] Retry on 429 and 5xx with exponential backoff, jitter, and a bounded attempt count
- [x] Circuit breaker per provider (closed, open, half-open), with tests
- [x] Fallback chain per model. Fallback only before the first stream chunk.
- [x] Retry-storm guard: a global retry budget (for example, at most 10% of requests retried)

## M3: Caching

- [x] Exact-match cache in Redis. Key = hash(tenant, model, normalized messages, params).
- [x] TTL per model or route, from config
- [x] Semantic cache with a configurable similarity threshold. Off by default, enabled per route.
- [x] Cache hit-rate metrics

## M4: Governance and storage

- [x] PostgreSQL schema and Alembic migration: tenants, virtual_keys (hashed), budgets, usage_ledger
- [x] Virtual key authentication
- [x] Sliding-window rate limits in Redis (Lua script for atomicity)
- [x] Token and dollar budgets enforced before each call; model allowlist per key
- [x] Storage adapters for keys, budgets, and the usage ledger, selected by `STORAGE_BACKEND`. Tested on SQLite.
- [ ] Run the migrations and storage adapters against a real PostgreSQL server
- [x] Cost per request from `config/pricing.yaml` (unknown model: cost = `null`, with a warning). Local models: cost 0 with an explicit "local" flag.

## M5: Guardrails and telemetry

- [x] PII redaction for emails, SSNs, and API keys, tested on fixtures. Values are restored in the response.
- [x] OTLP trace export when an endpoint is configured
- [x] OpenTelemetry metrics and spans: prompt and completion tokens, cache hits, provider calls and cost context
- [ ] Optional: Prometheus and Grafana dashboard JSON in `deploy/`

## M6: Proof

- [x] Locust load test in `bench/`. Record p50 and p95 gateway overhead in `docs/BENCHMARKS.md`.
- [x] Fault-injection test: a provider returns 503 for N seconds. Verify the breaker opens and fallback works.
- [ ] Optional: vLLM benchmark, only if WSL2 with an NVIDIA GPU is available. Otherwise benchmark with Ollama and the mock provider, and say so in the README.
- [x] Write 2 to 3 real failure modes in `docs/FAILURE_MODES.md`
- [x] Fill in the README results section
- [ ] Seed script creates a demo tenant. `docker compose up` works from a clean clone. (Written; not yet run, because Docker was not available.)
- [ ] CI workflow passes on GitHub. (Written; the same checks pass locally.)

## Out of scope for the open-source version

- Anthropic, Gemini, and other commercial API adapters. They can be added later as protocol adapters, because the layering already supports them.