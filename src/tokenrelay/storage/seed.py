import asyncio
import hashlib
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def seed(database_url: str) -> None:
    engine = create_async_engine(database_url)
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "INSERT INTO tenants (id, name, created_at) "
                "VALUES (gen_random_uuid(), 'demo', now()) "
                "ON CONFLICT (name) DO NOTHING"
            )
        )
        key = os.getenv("TOKENRELAY_DEMO_KEY", "demo-token")
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        await connection.execute(
            text(
                "INSERT INTO virtual_keys (id, tenant_id, key_hash, model_allowlist, created_at) "
                "SELECT gen_random_uuid(), id, :digest, '*', now() "
                "FROM tenants WHERE name = 'demo' "
                "ON CONFLICT (key_hash) DO NOTHING"
            ),
            {"digest": digest},
        )
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(
        seed(
            os.getenv(
                "DATABASE_URL",
                "postgresql+asyncpg://tokenrelay:tokenrelay@localhost:5432/tokenrelay",
            )
        )
    )
