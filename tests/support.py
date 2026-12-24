"""Test doubles shared by several test modules."""

from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager

from sqlalchemy import Engine

from tokenrelay.core.governance import UsageRecord
from tokenrelay.core.providers import ProviderConfig, ProviderRegistryConfig, RouteConfig
from tokenrelay.core.schemas import (
    ChatChoice,
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ChatStreamChoice,
    ChatStreamChunk,
    ChatStreamDelta,
    Usage,
)
from tokenrelay.providers.registry import ProviderRegistry

MODEL = "mock-model"


def user(content: str) -> ChatMessage:
    return ChatMessage(role="user", content=content)


def reply(content: str | None, **message: object) -> ChatResponse:
    return ChatResponse(
        id="test",
        model=MODEL,
        choices=[ChatChoice(message=ChatMessage(role="assistant", content=content, **message))],
        usage=Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
    )


def chunk(content: str | None = None, finish: str | None = None, **delta: object):
    return ChatStreamChunk(
        id="test",
        model=MODEL,
        choices=[
            ChatStreamChoice(delta=ChatStreamDelta(content=content, **delta), finish_reason=finish)
        ],
    )


class ScriptedProvider:
    """Records what it was sent. By default it echoes the last message back."""

    def __init__(
        self,
        name: str = "mock",
        respond: Callable[[ChatRequest], ChatResponse] | None = None,
        stream: Callable[[ChatRequest], Iterator[ChatStreamChunk]] | None = None,
    ) -> None:
        self.name = name
        self.requests: list[ChatRequest] = []
        self._respond = respond or (lambda request: reply(str(request.messages[-1].content)))
        self._stream = stream

    async def chat(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return self._respond(request)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamChunk]:
        self.requests.append(request)
        assert self._stream is not None
        for item in self._stream(request):
            yield item


def registry(*providers: ScriptedProvider, **route: object) -> ProviderRegistry:
    names = [provider.name for provider in providers]
    built = ProviderRegistry(
        ProviderRegistryConfig(
            providers={
                name: ProviderConfig(name=name, protocol="mock", base_url="http://mock.local")
                for name in names
            },
            routes={MODEL: RouteConfig(providers=names, **route)},
        )
    )
    built._providers = {provider.name: provider for provider in providers}
    return built


class RecordingLedger:
    def __init__(self) -> None:
        self.records: list[UsageRecord] = []

    async def record(self, usage: UsageRecord) -> None:
        self.records.append(usage)


class _AsyncConnection:
    def __init__(self, connection) -> None:
        self._connection = connection

    async def execute(self, statement):
        return self._connection.execute(statement)


class AsyncEngineShim:
    """Runs the async adapters on a synchronous SQLite engine, since no async driver is installed."""

    def __init__(self, engine: Engine) -> None:
        self.sync = engine

    @asynccontextmanager
    async def begin(self):
        with self.sync.begin() as connection:
            yield _AsyncConnection(connection)
