from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.cache.redis_cache import RedisCache
from tokenrelay.core.schemas import ChatResponse


class FallbackCache:
    def __init__(self, redis_url: str) -> None:
        self.redis = RedisCache(redis_url)
        self.memory = InMemoryCache()

    async def get(self, key: str) -> ChatResponse | None:
        response = await self.redis.get(key)
        if response is not None:
            await self.memory.set(key, response, ttl_seconds=3600)
            return response
        return await self.memory.get(key)

    async def set(self, key: str, response: ChatResponse, ttl_seconds: int) -> None:
        await self.memory.set(key, response, ttl_seconds)
        await self.redis.set(key, response, ttl_seconds)
