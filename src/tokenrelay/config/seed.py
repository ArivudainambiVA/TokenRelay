"""Seed the demo tenant. Run with `python -m tokenrelay.config.seed` after migrating."""

import asyncio

from tokenrelay.config.settings import Settings
from tokenrelay.storage.repositories import create_storage_engine
from tokenrelay.storage.seed import DEMO_TENANT, SeedResult, seed_demo


async def run(settings: Settings) -> SeedResult:
    engine = create_storage_engine(settings.database_url)
    try:
        return await seed_demo(
            engine,
            key=settings.tokenrelay_demo_key.get_secret_value(),
            token_limit=settings.demo_token_limit,
            cost_limit=settings.demo_cost_limit,
        )
    finally:
        await engine.dispose()


def describe(result: SeedResult) -> str:
    if result.generated_key is not None:
        return (
            f"Seeded tenant '{DEMO_TENANT}'. Its virtual key is shown only this once:\n"
            f"{result.generated_key}"
        )
    if result.key_created:
        return f"Seeded tenant '{DEMO_TENANT}' with the key from TOKENRELAY_DEMO_KEY."
    return f"Tenant '{DEMO_TENANT}' already has a key. Nothing to add."


if __name__ == "__main__":
    print(describe(asyncio.run(run(Settings()))))
