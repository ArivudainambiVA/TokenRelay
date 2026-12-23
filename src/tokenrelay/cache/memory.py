import time

from tokenrelay.core.schemas import ChatResponse


class InMemoryCache:
    def __init__(self) -> None:
        self._values: dict[str, tuple[ChatResponse, float]] = {}

    async def get(self, key: str) -> ChatResponse | None:
        entry = self._values.get(key)
        if entry is None:
            return None
        response, expires_at = entry
        if time.monotonic() >= expires_at:
            del self._values[key]
            return None
        return response

    async def set(self, key: str, response: ChatResponse, ttl_seconds: int) -> None:
        self._values[key] = (response, time.monotonic() + ttl_seconds)
