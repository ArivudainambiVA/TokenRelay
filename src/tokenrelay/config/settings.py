from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"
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
