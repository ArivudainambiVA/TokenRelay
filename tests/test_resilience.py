import pytest
from support import MODEL, ScriptedProvider, chunk, registry, user

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.schemas import ChatRequest
from tokenrelay.resilience.circuit_breaker import CircuitBreaker, CircuitState
from tokenrelay.resilience.retry import RetryPolicy
from tokenrelay.resilience.retry_budget import RetryBudget
from tokenrelay.service.chat import ChatService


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


REQUEST = ChatRequest(model=MODEL, messages=[user("hi")])


async def call(service: ChatService, stream: bool) -> None:
    if stream:
        async for _ in service.stream(REQUEST):
            pass
    else:
        await service.chat(REQUEST)


@pytest.mark.parametrize("stream", [False, True])
async def test_outage_opens_the_circuit_falls_back_and_recovers(
    stream: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 0.0
    monkeypatch.setattr("tokenrelay.resilience.circuit_breaker.monotonic", lambda: now)

    def outage(_: ChatRequest):
        raise ProviderError("primary", 503, "unavailable")

    primary = ScriptedProvider("primary", respond=outage, stream=outage)
    fallback = ScriptedProvider("fallback", stream=lambda _: iter([chunk("ok")]))
    service = ChatService(registry(primary, fallback), retry_attempts=1)

    # The recovery period must run from the last real failure, not the last refused call.
    for now in range(0, 28, 2):
        await call(service, stream)
    assert len(primary.requests) == 5
    assert len(fallback.requests) == 14

    now = 8 + 30
    await call(service, stream)
    assert len(primary.requests) == 6


@pytest.mark.parametrize("stream", [False, True])
async def test_rejected_requests_do_not_open_the_circuit(stream: bool) -> None:
    def reject(_: ChatRequest):
        raise ProviderError("mock", 400, "unsupported response_format")

    service = ChatService(registry(ScriptedProvider(respond=reject, stream=reject)))
    for _ in range(6):
        with pytest.raises(ProviderError, match="unsupported"):
            await call(service, stream)


async def test_stream_failure_after_the_first_chunk_does_not_fall_back() -> None:
    def broken(_: ChatRequest):
        yield chunk("partial")
        raise ProviderError("primary", 503, "gone")

    fallback = ScriptedProvider("fallback", stream=lambda _: iter([chunk("other")]))
    primary = ScriptedProvider("primary", stream=broken)
    received = []
    with pytest.raises(ProviderError, match="gone"):
        async for item in ChatService(registry(primary, fallback)).stream(REQUEST):
            received.append(item.choices[0].delta.content)
    assert received == ["partial"]
    assert fallback.requests == []
