# Failure modes

## FM-001: A failing provider slows down every request
- **Symptom:** A failing provider keeps receiving traffic and adds latency to every request.
- **Root cause:** Nothing remembered that the provider was failing. Later, a second fault was found for streams: each call refused by an open circuit counted as a new failure and restarted the 30-second wait, so under steady traffic the circuit never closed again.
- **Fix:** A circuit breaker per provider opens after 5 failed requests in a row and lets a trial request through after 30 seconds. Refused calls no longer count as failures.
- **Test:** `tests/test_resilience.py::test_outage_opens_the_circuit_falls_back_and_recovers`, for both plain and streaming requests.
- **Limit:** Breaker state is kept per process, so each worker has to discover an outage itself.

## FM-002: Fallback starts after part of a stream was sent
- **Symptom:** The client receives text from two providers in one answer.
- **Root cause:** Fallback did not check whether the first chunk had already reached the client.
- **Fix:** After the first chunk, an error ends the stream with an SSE error event and no `[DONE]`. Fallback happens only before the first chunk.
- **Test:** `tests/test_resilience.py::test_stream_failure_after_the_first_chunk_does_not_fall_back` and the `mid-stream-error` case in `tests/test_accounting.py`.

## FM-003: Personal data leaves the gateway, or its removal breaks the answer
- **Symptom:** First, emails, SSNs, and API keys were sent to providers unchanged. After redaction was added, callers received `[REDACTED_EMAIL]` in place of their own data, so exact-quote citation checks failed.
- **Root cause:** Prompts went straight to the provider. The first fix then replaced values with a fixed label and kept no way back.
- **Fix:** Each distinct value becomes a numbered placeholder before the cache and the provider call, and is restored in the response. See [ADR 0004](adr/0004-reversible-redaction.md).
- **Test:** `tests/test_guardrails.py`, including cache contents, split stream chunks, and JSON escaping.
- **Limit:** Only patterns are detected, so names and addresses pass through. A placeholder that the model rewrites is not restored.

## FM-004: The semantic cache answers a different question
- **Symptom:** A request that shares a long system prompt or context with an earlier one receives the earlier answer.
- **Root cause:** Similarity was measured over the whole prompt. The shared text dominated the score and hid the different question.
- **Fix:** The cache is off by default and enabled per route. Everything except the final user message must match exactly, and only that message is compared by similarity. See [ADR 0003](adr/0003-semantic-cache-scope.md).
- **Test:** `tests/test_cache.py`, with a long shared system prompt, a long shared context message, and the context inside the final message.
- **Limit:** On routes that enable it, one changed word in a message of 13 to 50 words can still match at the default threshold.

## FM-005: One client's bad requests block a provider for everyone
- **Symptom:** After 5 invalid requests in a row, all tenants get 503 for that provider. An unsupported `response_format` is enough to cause it.
- **Root cause:** The circuit breaker counted every provider error, including 400 responses that only say the request was wrong.
- **Fix:** Only retryable errors (429, 5xx, timeouts, and connection failures) count.
- **Test:** `tests/test_resilience.py::test_rejected_requests_do_not_open_the_circuit`.

## FM-006: Requests take seconds when Redis is down (open)
- **Symptom:** With `REDIS_URL` pointing at a port where nothing listens, a mock request took 12.4 seconds on a cache miss and 8.2 seconds on a hit (Windows 11, measured 2026-12-24). The answers are still correct.
- **Root cause:** The cache falls back to memory and the rate limiter lets requests through, but each Redis operation first waits about 4 seconds for the connection to fail. A miss makes three such calls.
- **Workaround:** Set `REDIS_URL=memory://` when you run without Redis.
- **Possible fix:** Skip Redis for a short time after a connection failure. Not implemented.
- **Limit:** Rate limits are not enforced while Redis is down.

## Other known limits

- Retries are limited to 10% of requests per minute. With fewer than 10 requests in that minute, a failed call is not retried; it goes straight to the next provider.
- The in-process response cache has no size limit. Entries are removed only when they are read after they expire.
- Budget limits can be exceeded by the completions of requests already in progress. See [ADR 0005](adr/0005-governance-storage.md).
