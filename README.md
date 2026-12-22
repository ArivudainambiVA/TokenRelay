# TokenRelay

One OpenAI-compatible endpoint in front of several LLM providers. It adds retries, circuit breakers, automatic fallback, two-tier caching, per-tenant budgets, PII redaction, and per-request cost telemetry.

**Status:** scaffold only. See `docs/ROADMAP.md`.

## Planned features

- Unified `/v1/chat/completions` API across OpenAI, Anthropic, Gemini, Ollama, and vLLM
- Exponential backoff with jitter, circuit breakers, and fallback on 429 and 5xx
- Exact-match cache (Redis) plus semantic cache (embeddings), with configurable TTLs
- Virtual API keys with token and dollar budgets, sliding-window rate limits, and model allowlists
- PII redaction (emails, SSNs, API keys) before prompts leave the network
- Telemetry: TTFT, tokens/sec, token counts, cache hit rate, and cost per request

## Quick start

```powershell
uv sync --extra dev
copy .env.example .env
docker compose up -d
curl http://localhost:8000/health
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Architecture decisions](docs/adr/)
- [Benchmarks](docs/BENCHMARKS.md)
- [Failure modes](docs/FAILURE_MODES.md)
- [Roadmap](docs/ROADMAP.md)

## Results

Filled in after benchmarks are run. See [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Why not LiteLLM?

To be written after the build. Explain what this gateway does differently, and why.