import json

from fastapi import FastAPI
from pydantic import HttpUrl

from tokenrelay.api.app import create_app
from tokenrelay.cache.fallback import FallbackCache
from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.cache.semantic import LocalSemanticCache
from tokenrelay.config.pricing import load_pricing
from tokenrelay.config.providers import load_provider_config
from tokenrelay.config.settings import Settings
from tokenrelay.core.ports import BudgetStore, KeyStore, RateLimiter, ResponseCache, UsageLedger
from tokenrelay.core.providers import ProviderConfig, ProviderRegistryConfig, RouteConfig
from tokenrelay.governance.budgets import InMemoryBudgetStore
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.governance.rate_limit import InMemoryRateLimiter
from tokenrelay.governance.redis_limiter import RedisSlidingWindowLimiter
from tokenrelay.guardrails.pii import PiiRedactor
from tokenrelay.providers.registry import ProviderRegistry
from tokenrelay.service.chat import ChatService
from tokenrelay.storage.repositories import (
    DatabaseBudgetStore,
    DatabaseKeyStore,
    DatabaseUsageLedger,
    create_storage_engine,
)
from tokenrelay.telemetry.metrics import GatewayMetrics
from tokenrelay.telemetry.tracing import configure_tracing

IN_PROCESS_REDIS = "memory://"


def _load_providers(settings: Settings) -> ProviderRegistryConfig:
    try:
        return load_provider_config(settings.providers_config)
    except FileNotFoundError:
        return ProviderRegistryConfig(
            providers={
                "mock": ProviderConfig(
                    name="mock",
                    protocol="mock",
                    base_url=HttpUrl("http://mock.local"),
                )
            },
            routes={"mock-model": RouteConfig(providers=["mock"])},
        )


def _load_env_keys(settings: Settings) -> VirtualKeyRegistry | None:
    if not settings.virtual_keys_json:
        return None
    parsed_keys = json.loads(settings.virtual_keys_json)
    parsed_allowlists = (
        json.loads(settings.model_allowlists_json) if settings.model_allowlists_json else {}
    )
    if not isinstance(parsed_keys, dict) or not isinstance(parsed_allowlists, dict):
        raise TypeError("Virtual key settings must be JSON objects")
    return VirtualKeyRegistry(keys=parsed_keys, model_allowlists=parsed_allowlists)


def build_app(settings: Settings) -> FastAPI:
    configure_tracing(settings.otel_exporter_otlp_endpoint)

    cache: ResponseCache
    rate_limiter: RateLimiter
    if settings.redis_url == IN_PROCESS_REDIS:
        cache = InMemoryCache()
        rate_limiter = InMemoryRateLimiter()
    else:
        cache = FallbackCache(settings.redis_url)
        rate_limiter = RedisSlidingWindowLimiter(settings.redis_url)

    key_store: KeyStore | None
    budget_store: BudgetStore
    usage_ledger: UsageLedger | None = None
    engine = None
    if settings.storage_backend == "postgres":
        engine = create_storage_engine(settings.database_url)
        key_store = DatabaseKeyStore(engine)
        budget_store = DatabaseBudgetStore(engine)
        usage_ledger = DatabaseUsageLedger(engine)
    else:
        key_store = _load_env_keys(settings)
        budget_store = InMemoryBudgetStore()

    metrics = GatewayMetrics()
    pricing = load_pricing(settings.pricing_config)
    service = ChatService(
        ProviderRegistry(_load_providers(settings)),
        cache=cache,
        cache_ttl_seconds=settings.cache_ttl_seconds,
        semantic_cache=LocalSemanticCache(settings.semantic_cache_threshold),
        redactor=PiiRedactor(),
        metrics=metrics,
        pricing=pricing,
        retry_attempts=settings.retry_attempts,
    )
    return create_app(
        service,
        key_registry=key_store,
        rate_limiter=rate_limiter,
        budget_store=budget_store,
        rate_limit_requests=settings.rate_limit_requests,
        rate_limit_window_seconds=settings.rate_limit_window_seconds,
        metrics=metrics,
        pricing=pricing,
        usage_ledger=usage_ledger,
        on_shutdown=engine.dispose if engine is not None else None,
    )


app = build_app(Settings())
