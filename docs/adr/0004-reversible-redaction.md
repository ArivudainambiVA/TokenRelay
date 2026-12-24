# ADR 0004: Reversible PII redaction

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

Redaction replaced each value with a fixed label such as `[REDACTED_EMAIL]`. The caller received the label too, so clients that check quotes against their source text failed. Two different emails also became the same text.

## Decision

1. Each distinct value gets a numbered placeholder, such as `[REDACTED_EMAIL_1]`. Repeats of a value reuse its number.
2. The mapping from placeholder to value lives in memory for one request. It is never cached, logged, or sent out.
3. Values are restored in message content and tool-call arguments just before the response leaves the service layer. The cache sits below that step, so it stores placeholders. A cache hit is restored from the current request's mapping.
4. In streams, text that could be the start of a placeholder is held until the next chunk settles it. All other text passes straight through.
5. If the request already contains text such as `[REDACTED_EMAIL_1]`, that number is skipped and the text is left alone.
6. Input that is JSON is redacted one string literal at a time, so escapes stay valid. Values restored into JSON are escaped. JSON means tool-call arguments, responses to a JSON `response_format`, and non-streamed content that parses as JSON.

Redaction covers message text and names, tool-call arguments, tool descriptions and schemas, `response_format` schemas, stop sequences, and image URLs.

## Alternatives considered

- **Restore in the client:** every client would need the mapping, which would then leave the gateway.
- **Encrypt the value into the placeholder:** no mapping is needed, but the ciphertext reaches the provider, and long tokens are easily garbled by a model.

## Consequences

- If a model rewrites a placeholder (for example, drops the brackets), it is not restored and the caller sees the placeholder.
- The generic rule that treats any run of 32 or more letters and digits as a key is not applied to URLs or schemas, because it would break signed links and long property names. Known prefixes such as `sk-` are still caught there.
- The content of `data:` images, function names, tool-call IDs, and the tenant ID in `user` are not redacted. The tenant ID keeps cache entries separate per tenant, so do not use personal data as a tenant ID.
