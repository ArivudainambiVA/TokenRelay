# Failure modes

## FM-001: Upstream 503 causes all later requests to wait
- **Symptom:** A failing provider continues to receive traffic and adds latency to every request.
- **Root cause:** No per-provider failure state was preventing repeated calls.
- **Fix:** Added a per-provider closed/open/half-open circuit breaker with recovery timing.
- **Test added:** `tests/test_resilience.py` opens the circuit after repeated failures.

## FM-002: A stream is partially sent, then fallback starts
- **Symptom:** Fallback could produce mixed SSE responses from two providers.
- **Root cause:** Fallback logic was not tracking whether the first stream chunk reached the client.
- **Fix:** Streaming fallback now stops after the first chunk; later errors are returned instead of splicing providers.
- **Test added:** Streaming behavior is covered in `tests/test_m1.py`.

## FM-003: PII leaves the gateway in provider prompts
- **Symptom:** Email addresses, SSNs and API-key-like strings are forwarded unchanged.
- **Root cause:** Prompt data was passed directly to provider adapters.
- **Fix:** Added a PII redactor before cache and provider calls.
- **Test added:** `tests/test_guardrails.py` verifies each redaction category.