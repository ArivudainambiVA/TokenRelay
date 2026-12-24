import asyncio
import logging
import random
from collections.abc import AsyncGenerator
from contextlib import aclosing

from opentelemetry.trace import Span

from tokenrelay.cache.key import cache_key
from tokenrelay.core.errors import ProviderError
from tokenrelay.core.ports import Redactor, ResponseCache, SemanticCache
from tokenrelay.core.schemas import ChatRequest, ChatResponse, ChatStreamChunk
from tokenrelay.providers.registry import ProviderRegistry
from tokenrelay.resilience.circuit_breaker import CircuitBreaker
from tokenrelay.resilience.retry import RetryPolicy
from tokenrelay.resilience.retry_budget import RetryBudget
from tokenrelay.telemetry.metrics import GatewayMetrics
from tokenrelay.telemetry.tracing import mark_failed, tracer

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(
        self,
        registry: ProviderRegistry,
        cache: ResponseCache | None = None,
        cache_ttl_seconds: int = 3600,
        semantic_cache: SemanticCache | None = None,
        redactor: Redactor | None = None,
        metrics: GatewayMetrics | None = None,
        pricing: dict[str, dict[str, object]] | None = None,
        retry_attempts: int = 3,
    ) -> None:
        self.registry = registry
        self.retry = RetryPolicy(attempts=retry_attempts)
        self.retry_budget = RetryBudget()
        self.breakers: dict[str, CircuitBreaker] = {}
        self.cache = cache
        self.cache_ttl_seconds = cache_ttl_seconds
        self.semantic_cache = semantic_cache
        self.cache_hits = 0
        self.cache_misses = 0
        self.redactor = redactor
        self.metrics = metrics
        self.pricing = pricing or {}

    def _breaker(self, provider_name: str) -> CircuitBreaker:
        if provider_name not in self.breakers:
            self.breakers[provider_name] = CircuitBreaker()
        return self.breakers[provider_name]

    def _apply_cost(self, response: ChatResponse) -> ChatResponse:
        model_pricing = self.pricing.get(response.model)
        if model_pricing is None:
            logger.warning("Unknown model pricing for %s; cost reported as null", response.model)
            response.cost = None
            return response

        prompt_rate = float(str(model_pricing.get("cost_per_prompt_token", 0)))
        completion_rate = float(str(model_pricing.get("cost_per_completion_token", 0)))
        response.cost = (
            response.usage.prompt_tokens * prompt_rate
            + response.usage.completion_tokens * completion_rate
        )
        response.local = model_pricing.get("provider") == "local"
        return response

    async def chat(self, request: ChatRequest) -> ChatResponse:
        # Automatic exception recording is off because provider errors can echo prompt text.
        with tracer.start_as_current_span(
            "tokenrelay.chat", record_exception=False, set_status_on_exception=False
        ) as span:
            span.set_attribute("llm.model", request.model)
            try:
                if self.redactor is None:
                    return await self._complete(request, span)
                redacted = self.redactor.redact(request)
                return redacted.restore_response(await self._complete(redacted.request, span))
            except Exception as exc:
                mark_failed(span, exc)
                raise

    async def _complete(self, request: ChatRequest, span: Span) -> ChatResponse:
        cache = None if request.stream else self.cache
        semantic_cache = (
            self.semantic_cache
            if not request.stream and self.registry.semantic_cache_enabled(request.model)
            else None
        )
        if cache is not None or semantic_cache is not None:
            cached = await cache.get(cache_key(request)) if cache is not None else None
            if cached is None and semantic_cache is not None:
                cached = await semantic_cache.get(request)
            span.set_attribute("tokenrelay.cache.hit", cached is not None)
            if cached is not None:
                self.cache_hits += 1
                if self.metrics is not None:
                    self.metrics.record_cache_hit()
                return cached.model_copy(update={"cached": True})
            self.cache_misses += 1
            if self.metrics is not None:
                self.metrics.record_cache_miss()

        response = await self._call_providers(request, span)
        ttl_seconds = self.registry.ttl_for_model(request.model, self.cache_ttl_seconds)
        if cache is not None:
            await cache.set(cache_key(request), response, ttl_seconds)
        if semantic_cache is not None:
            await semantic_cache.set(request, response, ttl_seconds)
        return response

    async def _call_providers(self, request: ChatRequest, span: Span) -> ChatResponse:
        try:
            providers = self.registry.providers_for_model(request.model)
        except KeyError as exc:
            raise ProviderError("router", 404, str(exc)) from exc
        last_error: ProviderError | None = None
        self.retry_budget.record_request()
        for provider in providers:
            try:
                breaker = self._breaker(provider.name)
                breaker.before_call()
                try:
                    response = await self.retry.call(
                        provider.chat,
                        request,
                        retry_budget=self.retry_budget,
                    )
                except ProviderError as exc:
                    # A rejected request says nothing about the provider's health.
                    if exc.retryable:
                        breaker.record_failure()
                    raise
                breaker.record_success()
                response = self._apply_cost(response)
                if self.metrics is not None:
                    self.metrics.record_provider_call(
                        True,
                        response.usage.prompt_tokens,
                        response.usage.completion_tokens,
                    )
                span.set_attribute("llm.provider", provider.name)
                span.set_attribute("llm.prompt_tokens", response.usage.prompt_tokens)
                span.set_attribute("llm.completion_tokens", response.usage.completion_tokens)
                return response
            except ProviderError as exc:
                last_error = exc
                if self.metrics is not None:
                    self.metrics.record_provider_call(False)
                if exc.status_code == 400:
                    break
                continue
        if last_error is not None:
            raise last_error
        raise ProviderError("router", 502, "No provider accepted the request")

    async def stream(self, request: ChatRequest) -> AsyncGenerator[ChatStreamChunk, None]:
        # Not set as the current span: a generator can be resumed and closed in other contexts.
        span = tracer.start_span("tokenrelay.stream")
        span.set_attribute("llm.model", request.model)
        try:
            if self.redactor is None:
                chunks = self._stream_providers(request, span)
            else:
                redacted = self.redactor.redact(request)
                chunks = redacted.restore_stream(self._stream_providers(redacted.request, span))
            async with aclosing(chunks):
                async for chunk in chunks:
                    yield chunk
        except Exception as exc:
            mark_failed(span, exc)
            raise
        finally:
            span.end()

    async def _stream_providers(
        self, request: ChatRequest, span: Span
    ) -> AsyncGenerator[ChatStreamChunk, None]:
        try:
            providers = self.registry.providers_for_model(request.model)
        except KeyError as exc:
            raise ProviderError("router", 404, str(exc)) from exc

        last_error: ProviderError | None = None
        self.retry_budget.record_request()
        for provider in providers:
            breaker = self._breaker(provider.name)
            first_chunk = True
            for attempt in range(self.retry.attempts):
                # Outside the block below, so a refused call does not restart the open period.
                try:
                    breaker.before_call()
                except ProviderError as exc:
                    last_error = exc
                    break
                try:
                    async for chunk in provider.stream(request):
                        if first_chunk:
                            breaker.record_success()
                            span.set_attribute("llm.provider", provider.name)
                            first_chunk = False
                        yield chunk
                    if first_chunk:
                        breaker.record_success()
                    return
                except ProviderError as exc:
                    if exc.retryable:
                        breaker.record_failure()
                    last_error = exc
                    if not first_chunk:
                        raise
                    if exc.status_code == 400:
                        raise
                    if (
                        exc.retryable
                        and attempt < self.retry.attempts - 1
                        and self.retry_budget.can_retry()
                    ):
                        self.retry_budget.record_retry()
                        delay = min(
                            self.retry.base_delay_seconds * (2**attempt),
                            self.retry.max_delay_seconds,
                        )
                        await asyncio.sleep(delay * (0.5 + random.random()))
                        continue
                    break
        if last_error is not None:
            raise last_error
        raise ProviderError("router", 502, "No provider accepted the stream")
