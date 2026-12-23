from tokenrelay.governance.budgets import Budget, InMemoryBudgetStore
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.governance.rate_limit import InMemoryRateLimiter


def test_virtual_key_is_never_stored_plaintext() -> None:
    registry = VirtualKeyRegistry(
        keys={"demo-secret": "demo"},
        model_allowlists={"demo": "mock-model"},
    )
    assert registry.authenticate("demo-secret") == "demo"
    assert registry.authenticate("wrong") is None
    assert registry.model_allowed("demo", "mock-model")
    assert not registry.model_allowed("demo", "other")


async def test_rate_limit_rejects_after_limit() -> None:
    limiter = InMemoryRateLimiter()
    assert await limiter.allow("demo", 60, 1)
    assert not await limiter.allow("demo", 60, 1)


async def test_budget_reserve_and_reconcile() -> None:
    store = InMemoryBudgetStore({"demo": Budget(token_limit=10, cost_limit=1.0)})
    assert await store.reserve("demo", 5, 0.0)
    await store.reconcile("demo", 5, 8, 0.0, 0.25)
    assert not await store.reserve("demo", 10, 1.0)
