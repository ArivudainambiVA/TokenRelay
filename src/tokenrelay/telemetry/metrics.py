from dataclasses import dataclass

from opentelemetry import metrics as otel_metrics


@dataclass
class GatewayMetrics:
    cache_hits: int = 0
    cache_misses: int = 0
    provider_calls: int = 0
    provider_failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def __post_init__(self) -> None:
        meter = otel_metrics.get_meter("tokenrelay")
        self._cache_hits = meter.create_counter("tokenrelay.cache_hits")
        self._cache_misses = meter.create_counter("tokenrelay.cache_misses")
        self._provider_calls = meter.create_counter("tokenrelay.provider_calls")
        self._provider_failures = meter.create_counter("tokenrelay.provider_failures")
        self._prompt_tokens = meter.create_counter("tokenrelay.prompt_tokens")
        self._completion_tokens = meter.create_counter("tokenrelay.completion_tokens")

    def record_cache_hit(self) -> None:
        self.cache_hits += 1
        self._cache_hits.add(1)

    def record_cache_miss(self) -> None:
        self.cache_misses += 1
        self._cache_misses.add(1)

    def record_provider_call(
        self,
        success: bool,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        self.provider_calls += 1
        self._provider_calls.add(1)
        if not success:
            self.provider_failures += 1
            self._provider_failures.add(1)
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        self._prompt_tokens.add(prompt_tokens)
        self._completion_tokens.add(completion_tokens)
