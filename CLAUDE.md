# TokenRelay: project rules

Multi-provider LLM gateway. It exposes an OpenAI-compatible `/v1/chat/completions` endpoint in front of any model server that speaks the OpenAI API (Ollama, vLLM, llama.cpp, LM Studio, and other compatible hosted endpoints). Open-source components only.

## Commands

- Setup: `uv sync --extra dev`
- Infrastructure: `docker compose up -d redis postgres`
- Run locally: `uv run uvicorn tokenrelay.main:app --reload`
- Test: `uv run pytest`
- Layer rules: `uv run lint-imports`
- Lint and type-check: `uv run ruff check . && uv run mypy src`
- Migrations (from M4): `uv run alembic upgrade head`

## Layer rules (enforced by `lint-imports`)

Read `docs/ARCHITECTURE.md` before adding a module. In short:

- Put code in the layer that owns the concern. Don't put it in whichever file is nearest.
- `core/` imports nothing else from TokenRelay. It holds schemas, errors, and ports.
- Capabilities (`providers/`, `resilience/`, `cache/`, `governance/`, `guardrails/`, `telemetry/`, `storage/`) never import `api/`, `service/`, or `config/`.
- `cache/`, `governance/`, and `guardrails/` must not import each other. The `service/` layer combines them.
- Only `config/` and `main.py` read environment variables or construct concrete adapters.

If an import contract fails, change the design. Don't add an exception to the contract.

## Provider rules

- Providers come from `config/providers.yaml`. A new endpoint that speaks the OpenAI API needs config only.
- New auth types go in `providers/auth/` as one class. New API formats go in `providers/` as one `ChatProvider` implementation.
- Secrets are referenced by environment variable name in the config file. Never put a secret value in the config file, the code, or a test fixture.
- Virtual API keys are stored as SHA-256 hashes, never in plaintext.

## Other rules

- Every provider call goes through `resilience/`. Adapters never retry on their own.
- Streaming fallback is allowed only before the first SSE chunk reaches the client. After that, send an SSE error event. Never splice two providers into one stream.
- Gateway overhead budget: under 10 ms p95 on the cache-miss path with the mock provider. Measure it. Don't assume it.
- Token counts for local models are estimates. Label them that way in responses and docs.
- Never log prompt text or API keys at INFO level. PII redaction runs before any outbound provider call.
- Costs come from `config/pricing.yaml`. For an unknown model, log a warning and report cost as `null`, never `0`.

## Definition of done

- `pytest` passes, and `ruff`, `mypy`, and `lint-imports` are clean.
- The relevant doc is updated (`ARCHITECTURE.md`, `BENCHMARKS.md`, or an ADR).
- The item is ticked in `docs/ROADMAP.md`.