from tokenrelay.core.ports import ChatProvider
from tokenrelay.core.providers import ProviderRegistryConfig
from tokenrelay.providers.mock import MockProvider
from tokenrelay.providers.openai_compatible import OpenAICompatibleProvider


class ProviderRegistry:
    def __init__(self, config: ProviderRegistryConfig) -> None:
        self._providers: dict[str, ChatProvider] = {}
        self._routes = config.routes

        for provider_name, provider_config in config.providers.items():
            provider: ChatProvider
            if provider_config.protocol == "mock":
                provider = MockProvider()
            elif provider_config.protocol == "openai_compatible":
                provider = OpenAICompatibleProvider(provider_config)
            else:
                raise ValueError(
                    f"Unsupported protocol {provider_config.protocol!r} for provider {provider_name}"
                )
            self._providers[provider_name] = provider

        for model_name, route in self._routes.items():
            unknown = [name for name in route.providers if name not in self._providers]
            if unknown:
                raise ValueError(f"Route {model_name!r} references unknown providers: {unknown}")

    def providers_for_model(self, model: str) -> list[ChatProvider]:
        route = self._routes.get(model)
        if route is None:
            raise KeyError(f"No provider route configured for model {model!r}")
        return [self._providers[name] for name in route.providers]

    def ttl_for_model(self, model: str, default_ttl: int) -> int:
        route = self._routes.get(model)
        if route is None:
            return default_ttl
        return route.ttl_seconds or default_ttl

    def semantic_cache_enabled(self, model: str) -> bool:
        route = self._routes.get(model)
        return route is not None and route.semantic_cache
