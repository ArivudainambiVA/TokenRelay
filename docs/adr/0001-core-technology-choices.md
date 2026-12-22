# ADR 0001: Core technology choices

- **Status:** Proposed
- **Date:** 2026-12-22

## Context

The gateway sits on every LLM call, so it needs low overhead, async I/O, and a clean way to add providers. It also needs shared state for caching, rate limits, and tenant budgets.

## Decision

- **FastAPI + httpx (async)** for the HTTP proxy and outbound calls.
- **Redis** for the exact cache, rate-limit windows, and circuit breaker state.
- **PostgreSQL** for tenants, hashed virtual keys, and the usage ledger.
- **Own provider adapters**, not LiteLLM. This keeps the design under our control and shows the adapter work. Revisit if time runs short.
- **OpenTelemetry** for metrics and traces, exported over OTLP.

## Alternatives considered

- **Go with net/http:** lower overhead, but more effort and a second language for the portfolio.
- **LiteLLM as the base:** fastest to ship, but it leaves little engineering to show.
- **Kong or Envoy AI gateway plugins:** strong in production, but they hide the logic we want to demonstrate.

## Consequences

- Each adapter must be updated when a provider changes its API.
- Python overhead has to be measured against the 10 ms target, not assumed to meet it.