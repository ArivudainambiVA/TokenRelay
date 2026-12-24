# ADR 0006: Trace export over OTLP/HTTP, without error messages

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

The service created spans, but no tracer provider was configured, so they went nowhere. Spans must not contain prompt text.

## Decision

1. Setting `OTEL_EXPORTER_OTLP_ENDPOINT` turns on batched export over OTLP/HTTP to `<endpoint>/v1/traces`. When it is empty, OpenTelemetry's no-op tracer stays in place.
2. Automatic exception recording is turned off. Provider error messages can quote the request, so a failed span carries only the error type, provider, and status code.
3. Streams get their own span, `tokenrelay.stream`, which ends when the stream ends.

## Alternatives considered

- **OTLP over gRPC:** also installed, but HTTP needs one port and passes through proxies more easily.
- **Record exceptions and scrub them:** any missed pattern would leak prompt text.

## Consequences

- Use the gateway's logs or the client-side error for the full provider message.
- Metrics are not exported over OTLP. They are available at `/metrics` as JSON.
