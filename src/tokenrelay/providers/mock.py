import asyncio
import time
from collections.abc import AsyncIterator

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


class MockProvider:
    name = "mock"

    def __init__(self, latency_seconds: float = 0.0, status_code: int | None = None) -> None:
        self.latency_seconds = latency_seconds
        self.status_code = status_code

    async def chat(self, request: ChatRequest) -> ChatResponse:
        await asyncio.sleep(self.latency_seconds)
        if self.status_code is not None:
            from tokenrelay.core.errors import ProviderError

            raise ProviderError(self.name, self.status_code, "injected mock failure")

        return ChatResponse(
            id=f"chatcmpl-mock-{int(time.time())}",
            model=request.model,
            choices=[
                ChatChoice(
                    index=0,
                    message=ChatMessage(role="assistant", content="This is a mock response."),
                    finish_reason="stop",
                )
            ],
            usage=Usage(prompt_tokens=1, completion_tokens=6, total_tokens=7),
        )

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamChunk]:
        await asyncio.sleep(self.latency_seconds)
        if self.status_code is not None:
            from tokenrelay.core.errors import ProviderError

            raise ProviderError(self.name, self.status_code, "injected mock failure")

        chunk_id = f"chatcmpl-mock-{int(time.time())}"
        yield ChatStreamChunk(
            id=chunk_id,
            model=request.model,
            choices=[
                ChatStreamChoice(
                    index=0,
                    delta=ChatStreamDelta(role="assistant", content="This is "),
                )
            ],
        )
        yield ChatStreamChunk(
            id=chunk_id,
            model=request.model,
            choices=[
                ChatStreamChoice(
                    index=0,
                    delta=ChatStreamDelta(content="a mock response."),
                    finish_reason="stop",
                )
            ],
        )
