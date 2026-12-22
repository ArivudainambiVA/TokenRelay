# TokenRelay: project rules

Multi-provider LLM gateway. It exposes an OpenAI-compatible `/v1/chat/completions` endpoint in front of OpenAI, Anthropic, Gemini, Ollama, and vLLM.

## Commands

- Setup: `uv sync --extra dev`
- Infrastructure: `docker compose up -d redis postgres`
- Run locally: `uv run uvicorn tokenrelay.main:app --reload`
- Test: `uv run pytest`
- Lint and type-check: `uv run ruff check . && uv run mypy src`
- Migrations (from M4): `uv run alembic upgrade head`

## Architecture rules

- Provider adapters live in `src/tokenrelay/providers/`. Each one implements the `ChatProvider` protocol. Only adapters import provider SDKs or know provider-specific formats.
- `schemas.py` holds the canonical request and response models, in OpenAI shape. Every adapter converts to and from these.
- Retries, circuit breakers, and fallback live in `resilience/`, not inside adapters.
- Caching lives in `cache/`. The exact-match layer (Redis) runs first, then the semantic layer (embeddings). Cache keys must include model, normalized parameters, and tenant ID.
- Streaming: a fallback is allowed only before the first SSE chunk reaches the client. After that, send an SSE error event. Never splice two providers into one stream.
- Gateway overhead budget: under 10 ms p95 on the cache-miss path with a mock provider. Measure it. Don't assume it.
- Provider keys come from environment variables only. Virtual API keys are stored as SHA-256 hashes, never in plaintext.

## Guardrails

- Never log prompt text or API keys at INFO level.
- PII redaction runs before any outbound provider call.
- Costs come from `config/pricing.yaml`. For an unknown model, log a warning and report cost as `null`, never `0`.

## Definition of done

- `pytest` passes, and `ruff` and `mypy` are clean.
- The relevant doc is updated (`ARCHITECTURE.md`, `BENCHMARKS.md`, or an ADR).
- The item is ticked in `docs/ROADMAP.md`.