from collections.abc import AsyncGenerator, AsyncIterator
from typing import Protocol

from tokenrelay.core.governance import Principal, UsageRecord
from tokenrelay.core.schemas import ChatRequest, ChatResponse, ChatStreamChunk


class ChatProvider(Protocol):
    """A model backend. Each adapter implements this. The service layer depends only on this."""

    name: str

    async def chat(self, request: ChatRequest) -> ChatResponse: ...
    def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamChunk]: ...


class ResponseCache(Protocol):
    """Stores complete responses under an exact request key."""

    async def get(self, key: str) -> ChatResponse | None: ...

    async def set(self, key: str, response: ChatResponse, ttl_seconds: int) -> None: ...


class SemanticCache(Protocol):
    """Finds a stored response for a request that is worded differently but otherwise identical."""

    async def get(self, request: ChatRequest) -> ChatResponse | None: ...

    async def set(self, request: ChatRequest, response: ChatResponse, ttl_seconds: int) -> None: ...


class RedactedRequest(Protocol):
    """A request that is safe to send out, plus what is needed to undo the redaction."""

    @property
    def request(self) -> ChatRequest: ...

    def restore_response(self, response: ChatResponse) -> ChatResponse: ...

    def restore_stream(
        self, chunks: AsyncGenerator[ChatStreamChunk, None]
    ) -> AsyncGenerator[ChatStreamChunk, None]: ...


class Redactor(Protocol):
    """Removes sensitive values from a request before it leaves the network."""

    def redact(self, request: ChatRequest) -> RedactedRequest: ...


class RateLimiter(Protocol):
    async def allow(self, tenant_id: str, window_seconds: int, limit: int) -> bool: ...


class KeyStore(Protocol):
    async def resolve(self, key: str) -> Principal | None:
        """Return who the virtual key belongs to, or None if the key is unknown."""
        ...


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


class UsageLedger(Protocol):
    async def record(self, usage: UsageRecord) -> None: ...
