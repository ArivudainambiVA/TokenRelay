import secrets
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from tokenrelay.storage.models import Budget, Tenant, VirtualKey

DEMO_TENANT = "demo"


@dataclass(frozen=True)
class SeedResult:
    key_created: bool
    generated_key: str | None = field(default=None, repr=False)


async def seed_demo(
    engine: AsyncEngine, *, key: str, token_limit: int, cost_limit: Decimal
) -> SeedResult:
    """Create the demo tenant, key, and budget. Existing rows are left as they are.

    With an empty `key`, a key is generated the first time only. The caller gets the
    plaintext back once; the database stores its SHA-256 hash.
    """
    async with engine.begin() as connection:
        tenant_query = select(Tenant.id).where(Tenant.name == DEMO_TENANT)
        tenant_id = (await connection.execute(tenant_query)).scalar_one_or_none()
        if tenant_id is None:
            await connection.execute(insert(Tenant).values(name=DEMO_TENANT))
            tenant_id = (await connection.execute(tenant_query)).scalar_one()

        budget = await connection.execute(
            select(Budget.tenant_id).where(Budget.tenant_id == tenant_id)
        )
        if budget.first() is None:
            await connection.execute(
                insert(Budget).values(
                    tenant_id=tenant_id, token_limit=token_limit, cost_limit=cost_limit
                )
            )

        generated: str | None = None
        if key:
            owner_query = select(VirtualKey.tenant_id).where(
                VirtualKey.key_hash == VirtualKey.hash_key(key)
            )
            owner = (await connection.execute(owner_query)).scalar_one_or_none()
            if owner is not None and owner != tenant_id:
                raise ValueError("The demo key already belongs to another tenant")
            exists = owner is not None
        else:
            any_key = select(VirtualKey.id).where(VirtualKey.tenant_id == tenant_id).limit(1)
            exists = (await connection.execute(any_key)).first() is not None
            if not exists:
                key = generated = f"tr-{secrets.token_urlsafe(32)}"
        if not exists:
            await connection.execute(
                insert(VirtualKey).values(
                    tenant_id=tenant_id, key_hash=VirtualKey.hash_key(key), model_allowlist="*"
                )
            )
    return SeedResult(key_created=not exists, generated_key=generated)
