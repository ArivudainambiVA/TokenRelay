import pytest

from tokenrelay.core.errors import ProviderError
from tokenrelay.resilience.circuit_breaker import CircuitBreaker, CircuitState
from tokenrelay.resilience.retry import RetryPolicy
from tokenrelay.resilience.retry_budget import RetryBudget


async def flaky() -> str:
    flaky.calls += 1
    if flaky.calls < 3:
        raise ProviderError("mock", 503, "unavailable")
    return "ok"


flaky.calls = 0


async def test_retry_uses_backoff_and_succeeds() -> None:
    flaky.calls = 0
    policy = RetryPolicy(attempts=3, base_delay_seconds=0.001)
    assert await policy.call(flaky) == "ok"


async def test_circuit_breaker_opens_after_failures() -> None:
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=30)
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state == CircuitState.OPEN
    with pytest.raises(ProviderError):
        breaker.before_call()


def test_retry_budget_caps_retry_ratio() -> None:
    budget = RetryBudget(max_retry_ratio=0.10)
    for _ in range(10):
        budget.record_request()
    assert budget.can_retry()
    budget.record_retry()
    assert not budget.can_retry()
