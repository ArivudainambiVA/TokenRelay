import pytest
from fastapi.testclient import TestClient
from support import MODEL, RecordingLedger, ScriptedProvider, chunk, registry, reply, user

from tokenrelay.api.app import create_app
from tokenrelay.api.routes.chat import _events
from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.core.errors import ProviderError
from tokenrelay.core.schemas import ChatRequest
from tokenrelay.governance.budgets import Budget, InMemoryBudgetStore
from tokenrelay.service.accounting import UsageAccountant
from tokenrelay.service.chat import ChatService

BODY = {"model": MODEL, "messages": [{"role": "user", "content": "two words"}]}


def fail(*_: object):
    raise ProviderError("mock", 400, "bad request")


def fail_midway(_: object):
    yield chunk("partial answer")
    raise ProviderError("mock", 503, "gone")


def setup(provider: ScriptedProvider) -> tuple[TestClient, Budget, RecordingLedger]:
    budget = Budget(token_limit=1000, cost_limit=1.0)
    ledger = RecordingLedger()
    service = ChatService(registry(provider), cache=InMemoryCache())
    store = InMemoryBudgetStore({"anonymous": budget})
    client = TestClient(
        create_app(service, budget_store=store, usage_ledger=ledger), raise_server_exceptions=False
    )
    return client, budget, ledger


def test_cache_hits_are_marked_in_the_ledger() -> None:
    client, budget, ledger = setup(ScriptedProvider())
    assert client.post("/v1/chat/completions", json=BODY).json()["cached"] is False
    assert client.post("/v1/chat/completions", json=BODY).json()["cached"] is True
    assert [record.status for record in ledger.records] == ["completed", "cache_hit"]
    assert budget.tokens_used == 30


def crash(_: object):
    raise RuntimeError("adapter bug")


@pytest.mark.parametrize(
    ("provider", "stream", "status"),
    [
        (ScriptedProvider(respond=fail), False, 400),
        (ScriptedProvider(respond=crash), False, 500),
        (ScriptedProvider(stream=fail), True, 400),
        (ScriptedProvider(stream=lambda _: iter([])), True, 502),
        (ScriptedProvider(stream=fail_midway), True, 200),
    ],
    ids=["error", "crash", "stream-error", "empty-stream", "mid-stream-error"],
)
def test_failed_requests_release_the_reservation_and_are_recorded(
    provider: ScriptedProvider, stream: bool, status: int
) -> None:
    client, budget, ledger = setup(provider)
    response = client.post("/v1/chat/completions", json={**BODY, "stream": stream})
    assert response.status_code == status
    assert budget.tokens_used == 0
    (record,) = ledger.records
    assert (record.status, record.prompt_tokens, record.cost) == ("failed", 0, None)
    if status == 200:
        assert "provider_error" in response.text
        assert "[DONE]" not in response.text


async def test_client_disconnect_charges_only_what_was_streamed() -> None:
    provider = ScriptedProvider(stream=lambda _: iter([chunk("one two"), chunk("three")]))
    budget = Budget(token_limit=1000, cost_limit=1.0)
    ledger = RecordingLedger()
    accountant = UsageAccountant(InMemoryBudgetStore({"t": budget}), ledger)
    request = ChatRequest(model=MODEL, messages=[user("two words")])
    reservation = await accountant.reserve("t", request)
    assert reservation is not None

    stream = ChatService(registry(provider)).stream(request)
    events = _events(await anext(stream), stream, accountant, reservation)
    await anext(events)
    await events.aclose()

    (record,) = ledger.records
    assert (record.status, record.completion_tokens) == ("cancelled", 2)
    assert budget.tokens_used == 5


async def test_a_ledger_failure_does_not_lose_the_budget_update() -> None:
    class BrokenLedger:
        async def record(self, _: object) -> None:
            raise OSError

    budget = Budget(token_limit=1000, cost_limit=1.0)
    accountant = UsageAccountant(InMemoryBudgetStore({"t": budget}), BrokenLedger())
    reservation = await accountant.reserve("t", ChatRequest(model=MODEL, messages=[user("x")]))
    assert reservation is not None
    await accountant.settle_response(reservation, reply("ok"))
    assert budget.tokens_used == 15
