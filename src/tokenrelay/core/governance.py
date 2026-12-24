from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

UsageStatus = Literal["completed", "cache_hit", "failed", "cancelled"]


def parse_allowlist(value: str | None) -> frozenset[str] | None:
    """Parse a comma-separated model list. None means every model is allowed."""
    models = frozenset(item.strip() for item in (value or "").split(",") if item.strip())
    return None if not models or "*" in models else models


@dataclass(frozen=True)
class Principal:
    """The tenant behind a virtual key, and the models that key may call."""

    tenant_id: str
    allowed_models: frozenset[str] | None = None

    def allows(self, model: str) -> bool:
        return self.allowed_models is None or model in self.allowed_models


class UsageRecord(BaseModel):
    """One usage ledger entry. A cost of None means the model has no known price."""

    tenant_id: str
    model: str
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    cost: float | None = Field(default=None, ge=0)
    status: UsageStatus = "completed"
    estimated: bool = False
