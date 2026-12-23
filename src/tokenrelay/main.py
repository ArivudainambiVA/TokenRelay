import json

from pydantic import HttpUrl

from tokenrelay.api.app import create_app
from tokenrelay.cache.fallback import FallbackCache
from tokenrelay.cache.semantic import LocalSemanticCache
from tokenrelay.config.pricing import load_pricing
from tokenrelay.config.providers import load_provider_config
from tokenrelay.config.settings import Settings
from tokenrelay.core.providers import ProviderConfig, ProviderRegistryConfig, RouteConfig
from tokenrelay.governance.budgets import InMemoryBudgetStore
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.governance.redis_limiter import RedisSlidingWindowLimiter
from tokenrelay.guardrails.pii import PiiRedactor
from tokenrelay.providers.registry import ProviderRegistry
from tokenrelay.service.chat import ChatService
from tokenrelay.telemetry.metrics import GatewayMetrics

settings = Settings()

try:
    provider_config = load_provider_config(settings.providers_config)
except FileNotFoundError:
    provider_config = ProviderRegistryConfig(
        providers={
            "mock": ProviderConfig(
                name="mock",
                protocol="mock",
                base_url=HttpUrl("http://mock.local"),
            )
        },
        routes={"mock-model": RouteConfig(providers=["mock"])},
    )

registry = ProviderRegistry(provider_config)

cache = FallbackCache(settings.redis_url)
metrics = GatewayMetrics()
semantic_cache = LocalSemanticCache(settings.semantic_cache_threshold)
pricing = load_pricing(settings.pricing_config)
service = ChatService(
    registry,
    cache=cache,
    cache_ttl_seconds=settings.cache_ttl_seconds,
    semantic_cache=semantic_cache,
    redactor=PiiRedactor(),
    metrics=metrics,
    pricing=pricing,
    retry_attempts=settings.retry_attempts,
)

key_registry: VirtualKeyRegistry | None = None
if settings.virtual_keys_json:
    parsed_keys = json.loads(settings.virtual_keys_json)
    parsed_allowlists = (
        json.loads(settings.model_allowlists_json) if settings.model_allowlists_json else {}
    )
    if not isinstance(parsed_keys, dict) or not isinstance(parsed_allowlists, dict):
        raise TypeError("Virtual key settings must be JSON objects")
    key_registry = VirtualKeyRegistry(
        keys=parsed_keys,
        model_allowlists=parsed_allowlists,
    )

app = create_app(
    service,
    key_registry=key_registry,
    rate_limiter=RedisSlidingWindowLimiter(settings.redis_url),
    budget_store=InMemoryBudgetStore(),
    rate_limit_requests=settings.rate_limit_requests,
    rate_limit_window_seconds=settings.rate_limit_window_seconds,
    metrics=metrics,
    pricing=pricing,
)
