from dataclasses import dataclass


@dataclass
class Budget:
    token_limit: int
    cost_limit: float
    tokens_used: int = 0
    cost_used: float = 0.0


class InMemoryBudgetStore:
    def __init__(self, budgets: dict[str, Budget] | None = None) -> None:
        self._budgets = budgets or {}

    async def reserve(self, tenant_id: str, estimated_tokens: int, estimated_cost: float) -> bool:
        budget = self._budgets.get(tenant_id)
        if budget is None:
            return True
        allowed = (
            budget.tokens_used + estimated_tokens <= budget.token_limit
            and budget.cost_used + estimated_cost <= budget.cost_limit
        )
        if allowed:
            budget.tokens_used += estimated_tokens
            budget.cost_used += estimated_cost
        return allowed

    async def reconcile(
        self,
        tenant_id: str,
        estimated_tokens: int,
        actual_tokens: int,
        estimated_cost: float,
        actual_cost: float,
    ) -> None:
        budget = self._budgets.get(tenant_id)
        if budget is None:
            return
        budget.tokens_used += actual_tokens - estimated_tokens
        budget.cost_used += actual_cost - estimated_cost
