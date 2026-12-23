import json
from collections.abc import AsyncIterator

import httpx
from pydantic import ValidationError

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.providers import ProviderConfig
from tokenrelay.core.schemas import (
    ChatRequest,
    ChatResponse,
    ChatStreamChunk,
)
from tokenrelay.providers.auth.strategies import ProviderAuth


class OpenAICompatibleProvider:
    name: str

    def __init__(self, config: ProviderConfig) -> None:
        self.name = config.name
        self.base_url = str(config.base_url).rstrip("/")
        self.timeout = config.timeout_seconds
        self.auth = ProviderAuth(config.auth)

    async def _headers(self) -> dict[str, str]:
        if self.auth.config.type == "oauth2_client_credentials":
            return await self.auth.oauth_headers()
        return self.auth.headers()

    async def chat(self, request: ChatRequest) -> ChatResponse:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers={**await self._headers(), "Content-Type": "application/json"},
                    json=request.model_dump(exclude_none=True),
                )
                response.raise_for_status()
                chat_response = ChatResponse.model_validate(response.json())
                chat_response.estimated_tokens = self.name.lower() in {
                    "ollama",
                    "vllm",
                    "llamacpp",
                    "lmstudio",
                }
                return chat_response
            except httpx.HTTPStatusError as exc:
                raise ProviderError(
                    self.name,
                    exc.response.status_code,
                    exc.response.text,
                ) from exc
            except httpx.TimeoutException as exc:
                raise ProviderError(self.name, None, str(exc)) from exc
            except httpx.RequestError as exc:
                raise ProviderError(self.name, None, str(exc)) from exc
            except (json.JSONDecodeError, ValidationError, TypeError) as exc:
                raise ProviderError(self.name, 502, f"Invalid provider response: {exc}") from exc

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatStreamChunk]:
        stream_request = request.model_copy(update={"stream": True})
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers={**await self._headers(), "Content-Type": "application/json"},
                    json=stream_request.model_dump(exclude_none=True),
                ) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        payload = json.loads(data)
                        yield ChatStreamChunk.model_validate(payload)
            except httpx.HTTPStatusError as exc:
                raise ProviderError(self.name, exc.response.status_code, exc.response.text) from exc
            except httpx.TimeoutException as exc:
                raise ProviderError(self.name, None, str(exc)) from exc
            except httpx.RequestError as exc:
                raise ProviderError(self.name, None, str(exc)) from exc
            except (json.JSONDecodeError, ValidationError, TypeError) as exc:
                raise ProviderError(self.name, 502, f"Invalid stream response: {exc}") from exc
