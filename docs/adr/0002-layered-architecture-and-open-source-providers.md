# ADR 0002: Layered architecture and open-source provider model

- **Status:** Accepted
- **Date:** 2026-12-23

## Context

TokenRelay has many concerns: API, routing, resilience, caching, governance, guardrails, telemetry, and storage. Without structure, they tangle together, and every test becomes an integration test. Providers also need to be added without code changes wherever possible. The project should use only open-source components.

Target machine: Windows 11, Intel Iris Xe (no NVIDIA GPU). Docker and Ollama are not installed yet. This rules out running vLLM natively. Ollama runs on Windows and uses the CPU here.

## Decision

1. **Five layers with one-way dependencies:** API, service, capabilities, core, and a composition root. Each capability sits behind a port defined in `core/ports.py`.
2. **Layer rules are enforced, not just documented.** import-linter checks them in `uv run lint-imports`.
3. **Providers are configured as data.** A new endpoint that speaks the OpenAI API needs config only. A new auth type or API format needs one class.
4. **Open-source runtime:** Ollama is the default local provider, vLLM is optional (WSL2 with an NVIDIA GPU), and the mock provider is used for all tests.
5. **Semantic cache on Qdrant or in-process numpy**, not Redis Stack. Redis Stack bundles modules under licenses that differ from core Redis, and Qdrant is Apache-2.0.
6. **Optional extras for heavy dependencies:** sentence-transformers for the semantic cache, and Temporal, if it is ever used.

## Alternatives considered

- **Flat package with no layer rules:** fastest to start, but the structure erodes over time and tests end up needing the whole system.
- **Hard-coded adapters for each provider:** fine for three providers, but it does not meet the goal of connecting any endpoint without code.
- **A dependency-injection framework:** possible, but explicit wiring in one composition root is simpler to read.

## Consequences

- Adding a feature means choosing the right layer first. The import check catches mistakes.
- The composition root is the only place that knows which concrete adapters are used. Tests can swap in the mock provider.
- Before publishing, check the license of each dependency. The licenses above are the intended ones, but they should be confirmed against each package's current metadata.