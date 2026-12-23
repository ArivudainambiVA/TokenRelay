import redis.asyncio as redis
from pydantic import ValidationError

from tokenrelay.core.schemas import ChatResponse


class RedisCache:
    def __init__(self, redis_url: str) -> None:
        self._client = redis.from_url(redis_url, decode_responses=True)

    async def get(self, key: str) -> ChatResponse | None:
        try:
            payload = await self._client.get(key)
        except redis.RedisError:
            return None
        if payload is None:
            return None
        try:
            return ChatResponse.model_validate_json(payload)
        except (ValidationError, ValueError, TypeError):
            return None

    async def set(self, key: str, response: ChatResponse, ttl_seconds: int) -> None:
        try:
            await self._client.set(key, response.model_dump_json(), ex=ttl_seconds)
        except redis.RedisError:
            return
