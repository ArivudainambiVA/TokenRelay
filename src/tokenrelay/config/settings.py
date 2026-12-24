from decimal import Decimal
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
    storage_backend: Literal["memory", "postgres"] = "memory"
    database_url: str = "postgresql+asyncpg://tokenrelay:tokenrelay@localhost:5432/tokenrelay"
    providers_config: str = "config/providers.yaml"
    pricing_config: str = "config/pricing.yaml"
    cache_ttl_seconds: int = 3600
    semantic_cache_threshold: float = 0.92
    rate_limit_requests: int = 60
    rate_limit_window_seconds: int = 60
    retry_attempts: int = 3
    virtual_keys_json: str = ""
    model_allowlists_json: str = ""
    otel_exporter_otlp_endpoint: str = ""
    tokenrelay_demo_key: SecretStr = SecretStr("")
    demo_token_limit: int = 100_000
    demo_cost_limit: Decimal = Decimal(10)
