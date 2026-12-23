from pathlib import Path

import yaml  # type: ignore[import-untyped]


def load_pricing(path: str) -> dict[str, dict[str, object]]:
    resolved = Path(path)
    if not resolved.exists():
        return {}
    data = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise TypeError("Pricing config must be a YAML mapping")
    models = data.get("models")
    if not isinstance(models, dict):
        return {}
    return models
