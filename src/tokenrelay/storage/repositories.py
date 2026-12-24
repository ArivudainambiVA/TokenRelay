"""PostgreSQL adapters for the governance ports."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from uuid import UUID

import asyncpg  # type: ignore[import-untyped]
from sqlalchemy import insert, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from tokenrelay.core.errors import StorageError
from tokenrelay.core.governance import Principal, UsageRecord, parse_allowlist
from tokenrelay.storage.models import Budget, UsageLedger, VirtualKey

_COST_PRECISION = Decimal("0.00000001")
_MODEL_LENGTH = 128


def create_storage_engine(database_url: str) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"timeout": 5},
    )


def _money(value: float) -> Decimal:
    return Decimal(str(value)).quantize(_COST_PRECISION)


@asynccontextmanager
async def _transaction(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    try:
        async with engine.begin() as connection:
            yield connection
    except (SQLAlchemyError, asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as exc:
        raise StorageError("Database operation failed") from exc


class DatabaseKeyStore:
    """Looks up virtual keys by hash on every request, so changes apply immediately."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def resolve(self, key: str) -> Principal | None:
        if not key:
            return None
        statement = select(VirtualKey.tenant_id, VirtualKey.model_allowlist).where(
            VirtualKey.key_hash == VirtualKey.hash_key(key)
        )
        async with _transaction(self._engine) as connection:
            row = (await connection.execute(statement)).first()
        if row is None:
            return None
        return Principal(str(row.tenant_id), parse_allowlist(row.model_allowlist))


class DatabaseBudgetStore:
    """Checks and updates a budget in one statement, so concurrent requests cannot overspend it."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def reserve(self, tenant_id: str, estimated_tokens: int, estimated_cost: float) -> bool:
        tenant = UUID(tenant_id)
        cost = _money(estimated_cost)
        statement = (
            update(Budget)
            .where(
                Budget.tenant_id == tenant,
                Budget.tokens_used + estimated_tokens <= Budget.token_limit,
                Budget.cost_used + cost <= Budget.cost_limit,
            )
            .values(
                tokens_used=Budget.tokens_used + estimated_tokens,
                cost_used=Budget.cost_used + cost,
            )
        )
        async with _transaction(self._engine) as connection:
            if (await connection.execute(statement)).rowcount:
                return True
            # No row was updated: either the budget is spent or the tenant has no budget.
            budget = await connection.execute(
                select(Budget.tenant_id).where(Budget.tenant_id == tenant)
            )
            return budget.first() is None

    async def reconcile(
        self,
        tenant_id: str,
        estimated_tokens: int,
        actual_tokens: int,
        estimated_cost: float,
        actual_cost: float,
    ) -> None:
        statement = (
            update(Budget)
            .where(Budget.tenant_id == UUID(tenant_id))
            .values(
                tokens_used=Budget.tokens_used + (actual_tokens - estimated_tokens),
                cost_used=Budget.cost_used + (_money(actual_cost) - _money(estimated_cost)),
            )
        )
        async with _transaction(self._engine) as connection:
            await connection.execute(statement)


class DatabaseUsageLedger:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def record(self, usage: UsageRecord) -> None:
        statement = insert(UsageLedger).values(
            tenant_id=UUID(usage.tenant_id),
            model=usage.model[:_MODEL_LENGTH],
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cost=None if usage.cost is None else _money(usage.cost),
            status=usage.status,
            estimated=usage.estimated,
        )
        async with _transaction(self._engine) as connection:
            await connection.execute(statement)
