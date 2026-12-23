# TokenRelay

TokenRelay is a local-first, OpenAI-compatible gateway for LLM providers. It exposes
`POST /v1/chat/completions` and `SSE` streaming in front of OpenAI-compatible model
servers such as Ollama, vLLM, llama.cpp and LM Studio.

It includes retry and circuit-breaker policies, provider fallback, exact and semantic
caching, virtual-key authentication, rate limits, budget checks, PII redaction,
governance storage models and request/usage telemetry.

## Status

- M0 scaffold: complete
- M1 unified API and provider registry: complete except live Ollama validation
- M2 resilience: implemented
- M3 caching: implemented
- M4 governance/storage: implemented
- M5 guardrails/telemetry: implemented
- M6 proof assets: load-test and fault-injection assets implemented; real benchmark
  values remain `TBD`

Live Ollama validation requires an installed Ollama service. GPU-backed vLLM validation
is optional and not expected on CPU-only Windows machines.

## Features

- OpenAI-compatible chat completions and SSE streaming
- Config-driven provider routing from `config/providers.yaml`
- `none`, API-key, bearer and OAuth2 client-credentials authentication
- Mock provider for deterministic tests and benchmarks
- Exponential retry with jitter and bounded attempts
- Per-provider circuit breakers and retry-storm budgets
- Pre-stream provider fallback
- Redis exact caching with an in-memory fallback
- Local in-process semantic cache
- Virtual-key hashes, model allowlists, Redis-style rate limiting and budget checks
- PostgreSQL models and Alembic migrations
- PII redaction for emails, SSNs and API-key-like strings
- Cache and provider metrics at `/metrics`

## Requirements

- Python 3.11+
- `uv`
- Docker and Docker Compose for Redis/PostgreSQL
- Ollama or another OpenAI-compatible server for live provider calls

## Quick start

```powershell
cd tokenrelay
uv sync --extra dev
Copy-Item .env.example .env
docker compose up -d redis postgres
uv run uvicorn tokenrelay.main:app --reload
```

Health check:

```powershell
Invoke-RestMethod http://localhost:8000/health
```

Call the mock provider:

```powershell
$body = @{
  model = "mock-model"
  messages = @(@{ role = "user"; content = "Hello" })
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
  -Method Post `
  -Uri http://localhost:8000/v1/chat/completions `
  -ContentType "application/json" `
  -Body $body
```

Streaming:

```powershell
Invoke-WebRequest `
  -Method Post `
  -Uri http://localhost:8000/v1/chat/completions `
  -ContentType "application/json" `
  -Body '{"model":"mock-model","messages":[{"role":"user","content":"Hello"}],"stream":true}'
```

## Ollama

Install Ollama and pull a small CPU-compatible model:

```powershell
ollama pull llama3.2:3b
```

Set `OLLAMA_BASE_URL=http://localhost:11434` in `.env`. The configured
`llama3.2:3b` route points to Ollama's `/v1/chat/completions` endpoint.
Local-model token counts are estimates.

Docker Desktop should use `OLLAMA_BASE_URL=http://host.docker.internal:11434`
for the `app` service.

## Configuration

Provider routes are configured in [config/providers.yaml](config/providers.yaml).
Secrets are referenced by environment-variable names and are never stored in YAML.
Pricing is configured in [config/pricing.yaml](config/pricing.yaml).

Environment variables include:

| Variable | Purpose |
|---|---|
| `OLLAMA_BASE_URL` | Ollama OpenAI-compatible base URL |
| `REDIS_URL` | Redis exact-cache URL |
| `DATABASE_URL` | PostgreSQL async connection URL |
| `PROVIDERS_CONFIG` | Provider YAML path |
| `PRICING_CONFIG` | Pricing YAML path |
| `CACHE_TTL_SECONDS` | Exact/semantic cache TTL |
| `SEMANTIC_CACHE_THRESHOLD` | Local semantic similarity threshold |
| `RETRY_ATTEMPTS` | Provider retry attempts |
| `VIRTUAL_KEYS_JSON` | JSON object mapping virtual key to tenant ID |
| `MODEL_ALLOWLISTS_JSON` | JSON object mapping tenant ID to comma-separated models |

Virtual API keys are always hashed with SHA-256 before storage. Example:

```text
VIRTUAL_KEYS_JSON={"demo-secret":"demo"}
MODEL_ALLOWLISTS_JSON={"demo":"mock-model,llama3.2:3b"}
```

## API behavior

Non-streaming responses use the OpenAI chat-completion shape. Streaming responses
use `text/event-stream` with one SSE event per provider chunk and finish with
`data: [DONE]`.

Provider fallback is allowed only until the first stream chunk is sent. After a
stream starts, a provider error is surfaced and the gateway does not splice
responses from multiple providers.

Unknown models return a 404 provider/router error. Upstream connection failures
return 502, upstream 429/5xx responses remain retryable, and circuit-open failures
return 503.

## Governance and storage

Virtual keys, budgets and usage ledger support are implemented in the storage
layer. For PostgreSQL:

```powershell
uv run alembic upgrade head
uv run python -m tokenrelay.storage.seed
```

The seed script creates a `demo` tenant and a virtual key. The default demo key
is only for local development; set `TOKENRELAY_DEMO_KEY` before seeding.

## Testing

```powershell
uv sync --extra dev
uv run pytest
uv run ruff check .
uv run mypy src
uv run lint-imports
```

Run all proof assets locally:

```powershell
uv run uvicorn tokenrelay.main:app
uv run locust -f bench/locustfile.py --host http://localhost:8000
```

The Locust UI is available at `http://localhost:8089`.

## Architecture

Dependencies point downward:

```text
api -> service -> capabilities -> core
        config/main composition root
```

The core contains canonical schemas and ports. Provider, resilience, cache,
governance, guardrail, telemetry and storage implementations remain independent
capabilities. Import contracts are enforced with Import Linter.

See [ARCHITECTURE.md](docs/ARCHITECTURE.md) and [ADRs](docs/adr/).

## Benchmark and delivery status

No benchmark number is invented. See [BENCHMARKS.md](docs/BENCHMARKS.md);
gateway overhead, p50/p95 and cache measurements remain `TBD` until a real run
is performed.

Failure behavior is documented in [FAILURE_MODES.md](docs/FAILURE_MODES.md).
Milestone status is maintained in [ROADMAP.md](docs/ROADMAP.md).

## License

Add and verify the project license before publishing. Confirm third-party package
licenses and semantic-cache model licenses before distribution.
