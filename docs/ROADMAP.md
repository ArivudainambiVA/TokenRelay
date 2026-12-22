# TokenRelay roadmap

Work top to bottom. Tick an item only when its tests pass.

## M0: Scaffold

- [x] Project layout, `pyproject.toml`, Dockerfile, docker-compose, health endpoint

## M1: Unified API

- [ ] Canonical request and response models in `schemas.py`
- [ ] `ChatProvider` protocol and OpenAI adapter (non-streaming)
- [ ] Ollama adapter through its OpenAI-compatible endpoint
- [ ] `POST /v1/chat/completions` end to end with a mock provider in tests
- [ ] SSE streaming passthrough
- [ ] Anthropic and Gemini adapters (message format, stop reasons, usage mapping)

## M2: Resilience

- [ ] Retry on 429 and 5xx with exponential backoff, jitter, and a bounded attempt count
- [ ] Circuit breaker per provider (closed, open, half-open), with tests
- [ ] Fallback chain per model. Fallback only before the first stream chunk.
- [ ] Retry-storm guard: a global retry budget (for example, at most 10% of requests retried)

## M3: Caching

- [ ] Exact-match cache in Redis. Key = hash(tenant, model, normalized messages, params).
- [ ] TTL per model or route, from config
- [ ] Semantic cache with `sentence-transformers` and a configurable threshold
- [ ] Cache hit-rate metrics

## M4: Governance

- [ ] PostgreSQL schema and Alembic migration: tenants, virtual_keys (hashed), budgets, usage_ledger
- [ ] Virtual key authentication middleware
- [ ] Sliding-window rate limits in Redis (Lua script for atomicity)
- [ ] Token and dollar budgets enforced before each call; model allowlist per key
- [ ] `config/pricing.yaml` and cost per request (unknown model: cost = `null`, with a warning)

## M5: Guardrails and telemetry

- [ ] PII redaction for emails, SSNs, and API keys, tested on fixtures
- [ ] OpenTelemetry metrics and spans: TTFT, tokens/sec, prompt and completion tokens, cache hits, cost
- [ ] Optional: Prometheus and Grafana dashboard JSON in `deploy/`

## M6: Proof

- [ ] Locust load test in `bench/`. Record p50 and p95 gateway overhead in `docs/BENCHMARKS.md`.
- [ ] Fault-injection test: a provider returns 503 for N seconds. Verify the breaker opens and fallback works.
- [ ] Write 2 to 3 real failure modes in `docs/FAILURE_MODES.md`
- [ ] Fill in the README results section
- [ ] Seed script creates a demo tenant. `docker compose up` works from a clean clone.