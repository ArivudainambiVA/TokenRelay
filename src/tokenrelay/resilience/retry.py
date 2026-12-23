import asyncio
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

from tokenrelay.core.errors import ProviderError
from tokenrelay.resilience.retry_budget import RetryBudget

T = TypeVar("T")


class RetryPolicy:
    def __init__(
        self,
        attempts: int = 3,
        base_delay_seconds: float = 0.1,
        max_delay_seconds: float = 2.0,
    ) -> None:
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self.attempts = attempts
        self.base_delay_seconds = base_delay_seconds
        self.max_delay_seconds = max_delay_seconds

    async def call(
        self,
        operation: Callable[..., Awaitable[T]],
        *args: object,
        retry_budget: RetryBudget | None = None,
        **kwargs: object,
    ) -> T:
        last_error: ProviderError | None = None
        for attempt in range(self.attempts):
            try:
                return await operation(*args, **kwargs)
            except ProviderError as exc:
                last_error = exc
                if (
                    not exc.retryable
                    or attempt == self.attempts - 1
                    or (retry_budget is not None and not retry_budget.can_retry())
                ):
                    raise
                if retry_budget is not None:
                    retry_budget.record_retry()
                delay = min(
                    self.base_delay_seconds * (2**attempt),
                    self.max_delay_seconds,
                )
                await asyncio.sleep(delay * (0.5 + random.random()))
        if last_error is not None:
            raise last_error
        raise RuntimeError("Retry policy did not execute an operation")
