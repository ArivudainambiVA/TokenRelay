# TokenRelay

TokenRelay is a local-first, OpenAI-compatible gateway for LLM providers. It exposes
`POST /v1/chat/completions` and `SSE` streaming in front of OpenAI-compatible model
servers such as Ollama, vLLM, llama.cpp and LM Studio.

It includes retry and circuit-breaker policies, provider fallback, exact caching,
opt-in semantic caching, virtual-key authentication, rate limits, budgets with a usage
ledger, reversible PII redaction and trace export.

## Status

- M0 scaffold: complete
- M1 unified API and provider registry: complete except live Ollama validation
- M2 resilience: implemented
- M3 caching: implemented
- M4 governance/storage: implemented; the database adapters are tested on SQLite and
  have not yet been run against a real PostgreSQL server
- M5 guardrails/telemetry: implemented, except the optional Grafana dashboard
- M6 proof: load test and failure modes done; `docker compose up` is written but has not
  been run yet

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
- `response_format` (`json_object` and `json_schema`) passed through to the provider
- Redis exact caching with an in-memory fallback
- Semantic cache, off by default and enabled per route
- Virtual keys (stored as hashes), model allowlists, rate limits and budgets
- Usage ledger in PostgreSQL, with one row per accepted request
- PII redaction for emails, SSNs and API-key-like strings. Providers and caches see
  placeholders; the caller gets the original values back
- OpenTelemetry traces over OTLP/HTTP, without prompt text
- Cache and provider metrics at `/metrics`

## Requirements

- Python 3.11+
- `uv`
- Docker and Docker Compose for Redis/PostgreSQL (optional for local development)
- Ollama or another OpenAI-compatible server for live provider calls

## Quick start

```powershell
cd tokenrelay
uv sync --extra dev
Copy-Item .env.example .env
docker compose up -d redis
uv run uvicorn tokenrelay.main:app --reload
```

Without Docker, set `REDIS_URL=memory://` in `.env`. The cache and rate limits then stay
in the gateway process. Don't leave `REDIS_URL` pointing at a server that isn't running:
each request then waits for failed connections (see FM-006 in
[FAILURE_MODES.md](docs/FAILURE_MODES.md)).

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
| `REDIS_URL` | Redis URL for the exact cache and rate limits, or `memory://` for in-process |
| `STORAGE_BACKEND` | `memory` (default, keys from the environment) or `postgres` |
| `DATABASE_URL` | PostgreSQL async connection URL, used by `postgres` and by Alembic |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP/HTTP collector base URL. Empty disables trace export |
| `PROVIDERS_CONFIG` | Provider YAML path |
| `PRICING_CONFIG` | Pricing YAML path |
| `CACHE_TTL_SECONDS` | Exact/semantic cache TTL |
| `SEMANTIC_CACHE_THRESHOLD` | Similarity needed for a semantic hit, on routes that enable it |
| `RETRY_ATTEMPTS` | Provider retry attempts |
| `VIRTUAL_KEYS_JSON` | JSON object mapping virtual key to tenant ID |
| `MODEL_ALLOWLISTS_JSON` | JSON object mapping tenant ID to comma-separated models |
| `TOKENRELAY_DEMO_KEY` | Virtual key for the demo tenant. Empty generates one |
| `DEMO_TOKEN_LIMIT`, `DEMO_COST_LIMIT` | Budget for the demo tenant |

Virtual API keys are always hashed with SHA-256 before storage. Example:

```text
VIRTUAL_KEYS_JSON={"demo-secret":"demo"}
MODEL_ALLOWLISTS_JSON={"demo":"mock-model,llama3.2:3b"}
```

To allow semantic cache hits for a model, set `semantic_cache: true` on its route. Do this
only where a slightly reworded question always has the same answer. See
[ADR 0003](docs/adr/0003-semantic-cache-scope.md).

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

By default the gateway keeps keys in memory and does not enforce budgets or record usage.
To load keys and budgets from PostgreSQL and write the usage ledger:

```powershell
docker compose up -d redis postgres
uv run alembic upgrade head
uv run python -m tokenrelay.config.seed
```

Then set `STORAGE_BACKEND=postgres` in `.env` and start the gateway. In this mode every
request needs a virtual key.

The seed command creates a `demo` tenant with a key and a budget. It uses
`TOKENRELAY_DEMO_KEY` if set; otherwise it generates a key and prints it once. You can run
it again safely.

To run everything in containers, use `docker compose up`. It migrates and seeds the
database before the app starts. If the key was generated, read it with
`docker compose logs seed`.

## Testing

```powershell
uv sync --extra dev
uv run pytest
uv run ruff check .
uv run mypy src
uv run lint-imports
```

The load test commands are in [BENCHMARKS.md](docs/BENCHMARKS.md).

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

## Results

Measured on a laptop (Intel Core i5-1345U, Windows 11) with Locust, 10 users and the mock
provider. Each value is the range over three 60-second runs.

| Scenario | p50 | p95 |
|---|---|---|
| Gateway overhead, cache miss | 2.96 to 3.52 ms | 6.32 to 7.82 ms |
| Exact cache hit (in-process cache) | 2.92 to 3.48 ms | 6.76 to 7.12 ms |

These times include the localhost HTTP round trip. They do not include Redis, PostgreSQL
or a real provider, because none was available for the run. See
[BENCHMARKS.md](docs/BENCHMARKS.md) for the commands, the baseline and what is still `TBD`.

Failure behavior is documented in [FAILURE_MODES.md](docs/FAILURE_MODES.md).
Milestone status is maintained in [ROADMAP.md](docs/ROADMAP.md).

## Running with CiteRAG and TrustLoop

Together, TokenRelay governs model access, [CiteRAG](https://github.com/ArivudainambiVA/CiteRAG)
retrieves permitted documents, and [TrustLoop](https://github.com/ArivudainambiVA/TrustLoop)
governs agent actions:

```text
TrustLoop --search_documents--> CiteRAG :8001
    |                              |
    +---------- LLM calls ---------+--> TokenRelay :8000 --> model server
```

1. Start TokenRelay on port 8000 and a configured model server. Use
   `REDIS_URL=memory://` for a single-process demo without Redis.
2. In CiteRAG, generate and index the sample documents, configure an API token,
   set `LLM_BASE_URL=http://localhost:8000/v1`, and start the API on port 8001.
3. In TrustLoop, set `LLM_BASE_URL=http://localhost:8000/v1`,
   `CITERAG_BASE_URL=http://localhost:8001`, and `CITERAG_API_KEY` to the
   CiteRAG token. Set `LLM_API_KEY` in both clients if TokenRelay requires a key.
   Use a model name configured in TokenRelay and installed on the model server.
4. Run `uv run trustloop run scenarios\documents.yaml`, review and approve the
   pending step, then run `uv run trustloop replay <run_id>`.

The combined flow was tested with a stub model, not a live LLM. See each project's
README for setup and authentication; keep tokens in environment variables or `.env`.

## License

Add and verify the project license before publishing. Confirm third-party package
licenses and semantic-cache model licenses before distribution.
