from fastapi import FastAPI

from tokenrelay import __version__
from tokenrelay.api.routes import chat, health
from tokenrelay.core.ports import RateLimiter
from tokenrelay.governance.budgets import InMemoryBudgetStore
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.service.chat import ChatService
from tokenrelay.telemetry.metrics import GatewayMetrics


def create_app(
    chat_service: ChatService,
    key_registry: VirtualKeyRegistry | None = None,
    rate_limiter: RateLimiter | None = None,
    budget_store: InMemoryBudgetStore | None = None,
    rate_limit_requests: int = 60,
    rate_limit_window_seconds: int = 60,
    metrics: GatewayMetrics | None = None,
    pricing: dict[str, dict[str, object]] | None = None,
) -> FastAPI:
    app = FastAPI(title="TokenRelay", version=__version__)
    app.state.chat_service = chat_service
    app.state.key_registry = key_registry
    app.state.rate_limiter = rate_limiter
    app.state.budget_store = budget_store
    app.state.rate_limit_requests = rate_limit_requests
    app.state.rate_limit_window_seconds = rate_limit_window_seconds
    app.state.metrics = metrics
    app.state.pricing = pricing
    app.include_router(health.router)
    app.include_router(chat.router)
    return app
