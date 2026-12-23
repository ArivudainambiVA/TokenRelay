import time


class InMemoryRateLimiter:
    def __init__(self) -> None:
        self._windows: dict[str, tuple[list[float], int]] = {}

    async def allow(self, tenant_id: str, window_seconds: int, limit: int) -> bool:
        now = time.monotonic()
        entries, current_limit = self._windows.get(tenant_id, ([], limit))
        active = [timestamp for timestamp in entries if now - timestamp < window_seconds]
        if len(active) >= current_limit:
            self._windows[tenant_id] = (active, current_limit)
            return False
        active.append(now)
        self._windows[tenant_id] = (active, limit)
        return True
