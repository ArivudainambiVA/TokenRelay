import redis.asyncio as redis


class RedisSlidingWindowLimiter:
    _SCRIPT = """
    local key = KEYS[1]
    local now = tonumber(ARGV[1])
    local window = tonumber(ARGV[2])
    local limit = tonumber(ARGV[3])
    redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
    local count = redis.call('ZCARD', key)
    if count >= limit then
        return 0
    end
    local seq_key = key .. ':seq'
    local seq = redis.call('INCR', seq_key)
    redis.call('EXPIRE', seq_key, window)
    redis.call('ZADD', key, now, tostring(now) .. '-' .. tostring(seq))
    redis.call('EXPIRE', key, window)
    return 1
    """

    def __init__(self, redis_url: str) -> None:
        self._client = redis.from_url(redis_url, decode_responses=True)
        self._script = self._client.register_script(self._SCRIPT)

    async def allow(self, tenant_id: str, window_seconds: int, limit: int) -> bool:
        try:
            import time

            result = await self._script(
                keys=[f"tokenrelay:rate:{tenant_id}"],
                args=[time.time(), window_seconds, limit],
            )
            return bool(result)
        except redis.RedisError:
            return True
