# ADR 0003: Semantic cache is opt-in and compares only the final user message

- **Status:** Accepted
- **Date:** 2026-12-24

## Context

The semantic cache compared words across the whole prompt. Requests that share a long system prompt or a long context message look almost identical by that measure, so an agent step or RAG question could receive the answer to a different question. A wrong answer costs more than a missed cache hit.

## Decision

1. The semantic cache is off by default. A route turns it on with `semantic_cache: true` in `config/providers.yaml`.
2. Everything except the text of the final user message must be identical: earlier messages, model, tenant, generation parameters, `response_format`, tools, and any images. This part is hashed.
3. The final user message is compared by word sequence, against `SEMANTIC_CACHE_THRESHOLD`. Word order counts, so "USD to EUR" does not match "EUR to USD".
4. Numbers, symbols, placeholders, and negations must match exactly, whatever the score.
5. Requests are not matched if they do not end with a user message, or if that message is longer than 50 words. In a long message, a changed question barely moves the score.

## Alternatives considered

- **Raise the threshold:** the score still rises with prompt length, so no threshold is safe.
- **Sentence embeddings:** better at paraphrases, but they need a model download and also score opposites such as "enable" and "disable" as similar. They can be added later behind the `SemanticCache` port.
- **Remove the feature:** safe, but it helps on FAQ-style routes with short questions.

## Consequences

- The hit rate is lower than before, by design. Real paraphrases usually miss.
- One changed word in a message of about 13 words or more can still match at the default threshold. Enable the cache only where a near-duplicate question has the same answer.
- Entries live in process memory, limited to 1,000 and not shared between workers.
