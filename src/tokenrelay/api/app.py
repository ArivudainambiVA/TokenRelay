import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from tokenrelay import __version__
from tokenrelay.api.routes import chat, health
from tokenrelay.core.errors import StorageError
from tokenrelay.core.ports import BudgetStore, KeyStore, RateLimiter, UsageLedger
from tokenrelay.service.accounting import UsageAccountant
from tokenrelay.service.chat import ChatService
from tokenrelay.telemetry.metrics import GatewayMetrics

logger = logging.getLogger(__name__)


async def _storage_unavailable(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("Governance storage is unavailable", exc_info=exc)
    error = {"message": "Governance storage is unavailable", "type": "storage_error"}
    return JSONResponse(status_code=503, content={"detail": {"error": error}})


def create_app(
    chat_service: ChatService,
    key_registry: KeyStore | None = None,
    rate_limiter: RateLimiter | None = None,
    budget_store: BudgetStore | None = None,
    rate_limit_requests: int = 60,
    rate_limit_window_seconds: int = 60,
    metrics: GatewayMetrics | None = None,
    pricing: dict[str, dict[str, object]] | None = None,
    usage_ledger: UsageLedger | None = None,
    on_shutdown: Callable[[], Awaitable[None]] | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        if on_shutdown is not None:
            await on_shutdown()

    app = FastAPI(title="TokenRelay", version=__version__, lifespan=lifespan)
    app.state.chat_service = chat_service
    app.state.key_registry = key_registry
    app.state.rate_limiter = rate_limiter
    app.state.accountant = UsageAccountant(budget_store, usage_ledger, pricing)
    app.state.rate_limit_requests = rate_limit_requests
    app.state.rate_limit_window_seconds = rate_limit_window_seconds
    app.state.metrics = metrics
    app.add_exception_handler(StorageError, _storage_unavailable)
    app.include_router(health.router)
    app.include_router(chat.router)
    return app
