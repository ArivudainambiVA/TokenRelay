import json
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import StaticPool, create_engine, event, insert, inspect, select, update
from sqlalchemy.dialects import postgresql
from support import MODEL, AsyncEngineShim, ScriptedProvider, chunk, registry

from tokenrelay.api.app import create_app
from tokenrelay.config.seed import describe
from tokenrelay.config.settings import Settings
from tokenrelay.core.errors import StorageError
from tokenrelay.core.governance import UsageRecord
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.main import build_app
from tokenrelay.service.chat import ChatService
from tokenrelay.storage.models import Base, Budget, Tenant, UsageLedger, VirtualKey
from tokenrelay.storage.repositories import (
    DatabaseBudgetStore,
    DatabaseKeyStore,
    DatabaseUsageLedger,
)
from tokenrelay.storage.seed import seed_demo

pytestmark = pytest.mark.filterwarnings("ignore:Dialect sqlite.*Decimal")

ROOT = Path(__file__).parents[1]
KEY = "test-virtual-key"


@pytest.fixture
def engine() -> AsyncEngineShim:
    sync = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(sync)
    return AsyncEngineShim(sync)


def add_tenant(
    engine: AsyncEngineShim, *, allowlist: str | None = None, tokens: int = 100, cost: str = "1"
) -> str:
    tenant = uuid4()
    with engine.sync.begin() as connection:
        connection.execute(insert(Tenant).values(id=tenant, name=str(tenant)))
        connection.execute(
            insert(VirtualKey).values(
                tenant_id=tenant, key_hash=VirtualKey.hash_key(KEY), model_allowlist=allowlist
            )
        )
        connection.execute(
            insert(Budget).values(tenant_id=tenant, token_limit=tokens, cost_limit=Decimal(cost))
        )
    return str(tenant)


def rows(engine: AsyncEngineShim, model: type[Base]) -> list:
    with engine.sync.connect() as connection:
        return list(connection.execute(select(model)))


async def test_key_store_resolves_by_hash_with_its_allowlist(engine: AsyncEngineShim) -> None:
    tenant = add_tenant(engine, allowlist="a, b")
    store = DatabaseKeyStore(engine)
    principal = await store.resolve(KEY)
    assert principal is not None
    assert principal.tenant_id == tenant
    assert principal.allows("b")
    assert not principal.allows("c")
    assert await store.resolve("wrong") is None
    assert await store.resolve("") is None
    assert KEY not in str(rows(engine, VirtualKey))


@pytest.mark.parametrize("allowlist", [None, "*"])
async def test_an_open_allowlist_permits_every_model(
    engine: AsyncEngineShim, allowlist: str | None
) -> None:
    add_tenant(engine, allowlist=allowlist)
    principal = await DatabaseKeyStore(engine).resolve(KEY)
    assert principal is not None and principal.allows("anything")
    env_store = VirtualKeyRegistry({KEY: "t"}, {"t": allowlist} if allowlist else {})
    assert env_store.model_allowed("t", "anything")


async def test_budget_stops_at_each_limit_and_reconciles(engine: AsyncEngineShim) -> None:
    tenant = add_tenant(engine, tokens=10, cost="1")
    store = DatabaseBudgetStore(engine)
    assert [await store.reserve(tenant, 4, 0.1) for _ in range(3)] == [True, True, False]
    assert not await store.reserve(tenant, 1, 0.9)

    await store.reconcile(tenant, 4, 6, 0.1, 0.25)
    (budget,) = rows(engine, Budget)
    assert budget.tokens_used == 10
    assert budget.cost_used == Decimal("0.35")
    assert not await store.reserve(tenant, 1, 0)
    assert await store.reserve(str(uuid4()), 10**6, 10**6), "a tenant without a budget is unlimited"


async def test_budget_check_and_update_are_one_postgresql_statement(
    engine: AsyncEngineShim,
) -> None:
    tenant = add_tenant(engine)
    statements = []
    event.listen(
        engine.sync, "before_execute", lambda _c, statement, *_: statements.append(statement)
    )
    assert await DatabaseBudgetStore(engine).reserve(tenant, 5, 0.5)
    (statement,) = statements
    sql = " ".join(str(statement.compile(dialect=postgresql.dialect())).split())
    assert sql.startswith("UPDATE budgets SET tokens_used=(budgets.tokens_used + ")
    assert "<= budgets.token_limit" in sql
    assert "<= budgets.cost_limit" in sql


async def test_ledger_keeps_null_and_zero_costs_apart(engine: AsyncEngineShim) -> None:
    tenant = add_tenant(engine)
    ledger = DatabaseUsageLedger(engine)
    for cost in (None, 0.0, 0.00000015):
        await ledger.record(
            UsageRecord(
                tenant_id=tenant, model="m" * 200, prompt_tokens=1, completion_tokens=2, cost=cost
            )
        )
    written = rows(engine, UsageLedger)
    assert [row.cost for row in written] == [None, Decimal(0), Decimal("0.00000015")]
    assert written[0].tenant_id == UUID(tenant)
    assert written[0].model == "m" * 128


async def test_database_failures_become_storage_errors() -> None:
    class Unreachable:
        def begin(self):
            raise ConnectionRefusedError

    with pytest.raises(StorageError):
        await DatabaseKeyStore(Unreachable()).resolve(KEY)


def gateway(engine: AsyncEngineShim, provider: ScriptedProvider, pricing=None) -> TestClient:
    return TestClient(
        create_app(
            ChatService(registry(provider), pricing=pricing),
            key_registry=DatabaseKeyStore(engine),
            budget_store=DatabaseBudgetStore(engine),
            usage_ledger=DatabaseUsageLedger(engine),
            pricing=pricing,
        )
    )


def post(client: TestClient, key: str = KEY, **body: object):
    return client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": MODEL, "messages": [{"role": "user", "content": "two words"}], **body},
    )


def test_requests_are_authorized_charged_and_recorded_in_the_database(
    engine: AsyncEngineShim,
) -> None:
    add_tenant(engine, allowlist=MODEL, tokens=20)
    prices = {MODEL: {"cost_per_prompt_token": 0.01, "cost_per_completion_token": 0.02}}
    provider = ScriptedProvider(stream=lambda _: iter([chunk("one two"), chunk("three", "stop")]))
    client = gateway(engine, provider, prices)

    assert post(client, key="wrong").status_code == 401
    assert post(client, model="other").status_code == 403
    assert post(client).status_code == 200
    streamed = post(client, stream=True)
    assert streamed.text.endswith("data: [DONE]\n\n")
    assert post(client).status_code == 402

    plain, stream = rows(engine, UsageLedger)
    assert (plain.prompt_tokens, plain.completion_tokens, plain.cost) == (10, 5, Decimal("0.2"))
    assert (plain.status, plain.estimated) == ("completed", False)
    assert (stream.prompt_tokens, stream.completion_tokens, stream.cost) == (3, 3, Decimal("0.09"))
    assert stream.estimated
    (budget,) = rows(engine, Budget)
    assert (budget.tokens_used, budget.cost_used) == (21, Decimal("0.29"))


@pytest.mark.parametrize("stream", [False, True])
def test_unknown_price_is_recorded_as_null(engine: AsyncEngineShim, stream: bool) -> None:
    add_tenant(engine)
    provider = ScriptedProvider(stream=lambda _: iter([chunk("hi", "stop")]))
    assert post(gateway(engine, provider), stream=stream).status_code == 200
    (row,) = rows(engine, UsageLedger)
    assert row.cost is None
    assert row.status == "completed"


def test_storage_outage_fails_closed_before_the_call_and_open_after_it(
    engine: AsyncEngineShim,
) -> None:
    add_tenant(engine)
    provider = ScriptedProvider()
    client = gateway(engine, provider)
    UsageLedger.__table__.drop(engine.sync)
    assert post(client).status_code == 200

    VirtualKey.__table__.drop(engine.sync)
    response = post(client)
    assert response.status_code == 503
    assert response.json()["detail"]["error"]["type"] == "storage_error"
    assert len(provider.requests) == 1


async def test_seed_generates_a_key_once_and_keeps_existing_usage(engine: AsyncEngineShim) -> None:
    limits = {"token_limit": 50, "cost_limit": Decimal(2)}
    first = await seed_demo(engine, key="", **limits)
    assert first.generated_key is not None
    assert first.generated_key in describe(first)
    assert await DatabaseKeyStore(engine).resolve(first.generated_key) is not None
    assert first.generated_key not in str(rows(engine, VirtualKey))

    with engine.sync.begin() as connection:
        connection.execute(update(Budget).values(tokens_used=7))
    again = await seed_demo(engine, key="", **limits)
    assert (again.key_created, again.generated_key) == (False, None)
    assert [budget.tokens_used for budget in rows(engine, Budget)] == [7]

    chosen = await seed_demo(engine, key="chosen-key", **limits)
    assert chosen.key_created and chosen.generated_key is None
    assert "chosen-key" not in describe(chosen)
    assert not (await seed_demo(engine, key="chosen-key", **limits)).key_created
    assert (len(rows(engine, Tenant)), len(rows(engine, VirtualKey))) == (1, 2)


async def test_seed_refuses_a_key_that_belongs_to_another_tenant(engine: AsyncEngineShim) -> None:
    add_tenant(engine)
    with pytest.raises(ValueError, match="another tenant"):
        await seed_demo(engine, key=KEY, token_limit=1, cost_limit=Decimal(1))


def test_migrations_create_the_columns_and_indexes_the_models_use() -> None:
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    revisions = list(ScriptDirectory.from_config(config).walk_revisions())
    migrated = create_engine("sqlite://", poolclass=StaticPool)
    with migrated.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            for revision in reversed(revisions):
                revision.module.upgrade()
        inspector = inspect(connection)
        for table in Base.metadata.sorted_tables:
            columns = {c["name"]: c["nullable"] for c in inspector.get_columns(table.name)}
            assert columns == {column.name: column.nullable for column in table.columns}
            indexes = {index["name"] for index in inspector.get_indexes(table.name)}
            assert indexes == {index.name for index in table.indexes}


def test_storage_backend_setting_selects_the_adapters() -> None:
    keys = json.dumps({KEY: "demo"})
    memory = build_app(Settings(_env_file=None, redis_url="memory://", virtual_keys_json=keys))
    assert isinstance(memory.state.key_registry, VirtualKeyRegistry)
    assert post(TestClient(memory)).status_code == 200

    database = build_app(
        Settings(
            _env_file=None,
            redis_url="memory://",
            virtual_keys_json=keys,
            storage_backend="postgres",
        )
    )
    assert isinstance(database.state.key_registry, DatabaseKeyStore)
    assert isinstance(database.state.accountant._budget_store, DatabaseBudgetStore)
    assert isinstance(database.state.accountant._ledger, DatabaseUsageLedger)
