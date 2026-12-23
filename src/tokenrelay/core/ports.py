from collections.abc import AsyncIterator
from typing import Protocol

from tokenrelay.core.schemas import ChatRequest, ChatResponse, ChatStreamChunk


class ChatProvider(Protocol):
    """A model backend. Each adapter implements this. The service layer depends only on this."""

    name: str

    async def chat(self, request: ChatRequest) -> ChatResponse: ...
    def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamChunk]: ...


class ResponseCache(Protocol):
    """Stores complete responses under a request key. Exact and semantic caches both implement this."""

    async def get(self, key: str) -> ChatResponse | None: ...

    async def set(self, key: str, response: ChatResponse, ttl_seconds: int) -> None: ...


class Redactor(Protocol):
    """Removes sensitive values from a request before it leaves the network."""

    def redact(self, request: ChatRequest) -> ChatRequest: ...


class RateLimiter(Protocol):
    async def allow(self, tenant_id: str, window_seconds: int, limit: int) -> bool: ...


class BudgetStore(Protocol):
    async def reserve(
        self, tenant_id: str, estimated_tokens: int, estimated_cost: float
    ) -> bool: ...
    async def reconcile(
        self,
        tenant_id: str,
        estimated_tokens: int,
        actual_tokens: int,
        estimated_cost: float,
        actual_cost: float,
    ) -> None: ...
