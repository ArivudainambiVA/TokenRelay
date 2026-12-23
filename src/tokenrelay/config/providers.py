import os
import re
from pathlib import Path

import yaml  # type: ignore[import-untyped]

from tokenrelay.core.providers import ProviderRegistryConfig

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}")


def _expand_config_value(value: object) -> object:
    if isinstance(value, str):

        def replace(match: re.Match[str]) -> str:
            env_name = match.group(1)
            default = match.group(3)
            return os.getenv(env_name, default or "")

        return _ENV_PATTERN.sub(replace, value)
    if isinstance(value, list):
        return [_expand_config_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _expand_config_value(item) for key, item in value.items()}
    return value


def load_provider_config(path: str) -> ProviderRegistryConfig:
    resolved = Path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Provider config not found: {resolved}")

    data = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("Provider config must be a YAML mapping")
    expanded = _expand_config_value(data)
    return ProviderRegistryConfig.model_validate(expanded)
