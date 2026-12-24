from pydantic import BaseModel, Field, HttpUrl


class ProviderAuthConfig(BaseModel):
    type: str = "none"
    env: str | None = None
    token_url: str | None = None
    client_id_env: str | None = None
    client_secret_env: str | None = None


class ProviderConfig(BaseModel):
    name: str
    protocol: str = "openai_compatible"
    base_url: HttpUrl
    auth: ProviderAuthConfig = Field(default_factory=ProviderAuthConfig)
    timeout_seconds: float = Field(default=60, gt=0)


class RouteConfig(BaseModel):
    providers: list[str] = Field(min_length=1)
    ttl_seconds: int | None = Field(default=None, gt=0)
    semantic_cache: bool = False


class ProviderRegistryConfig(BaseModel):
    providers: dict[str, ProviderConfig]
    routes: dict[str, RouteConfig]
