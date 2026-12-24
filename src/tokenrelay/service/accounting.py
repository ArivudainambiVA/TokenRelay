import asyncio
import logging
from dataclasses import dataclass

from tokenrelay.core.governance import UsageRecord, UsageStatus
from tokenrelay.core.ports import BudgetStore, UsageLedger
from tokenrelay.core.schemas import ChatRequest, ChatResponse

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Reservation:
    tenant_id: str
    model: str
    tokens: int
    cost: float


class UsageAccountant:
    """Reserves budget before a call, then settles it and writes the usage ledger."""

    def __init__(
        self,
        budget_store: BudgetStore | None = None,
        ledger: UsageLedger | None = None,
        pricing: dict[str, dict[str, object]] | None = None,
    ) -> None:
        self._budget_store = budget_store
        self._ledger = ledger
        self._pricing = pricing or {}
        self._pending: set[asyncio.Task[None]] = set()

    async def reserve(self, tenant_id: str, request: ChatRequest) -> Reservation | None:
        """Hold the estimated prompt cost. None means the tenant is over budget."""
        tokens = sum(len(str(message.content).split()) + 1 for message in request.messages)
        cost = self._cost(request.model, tokens, 0) or 0.0
        if self._budget_store is not None and not await self._budget_store.reserve(
            tenant_id, tokens, cost
        ):
            return None
        return Reservation(tenant_id, request.model, tokens, cost)

    async def settle_response(self, reservation: Reservation, response: ChatResponse) -> None:
        await self._settle(
            reservation,
            total_tokens=response.usage.total_tokens,
            usage=UsageRecord(
                tenant_id=reservation.tenant_id,
                model=reservation.model,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                cost=response.cost,
                status="cache_hit" if response.cached else "completed",
                estimated=response.estimated_tokens,
            ),
        )

    async def settle_stream(
        self, reservation: Reservation, completion_tokens: int, status: UsageStatus
    ) -> None:
        """Settle a stream from estimated counts, because chunks carry no usage."""
        await self._settle(
            reservation,
            total_tokens=reservation.tokens + completion_tokens,
            usage=UsageRecord(
                tenant_id=reservation.tenant_id,
                model=reservation.model,
                prompt_tokens=reservation.tokens,
                completion_tokens=completion_tokens,
                cost=self._cost(reservation.model, reservation.tokens, completion_tokens),
                status=status,
                estimated=True,
            ),
        )

    async def settle_failure(self, reservation: Reservation) -> None:
        """Return the whole reservation. A failed call is not charged."""
        await self._settle(
            reservation,
            total_tokens=0,
            usage=UsageRecord(
                tenant_id=reservation.tenant_id,
                model=reservation.model,
                prompt_tokens=0,
                completion_tokens=0,
                cost=self._cost(reservation.model, 0, 0),
                status="failed",
            ),
        )

    def _cost(self, model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
        pricing = self._pricing.get(model)
        if pricing is None:
            return None
        prompt_rate = float(str(pricing.get("cost_per_prompt_token", 0)))
        completion_rate = float(str(pricing.get("cost_per_completion_token", 0)))
        return prompt_tokens * prompt_rate + completion_tokens * completion_rate

    async def _settle(
        self, reservation: Reservation, *, total_tokens: int, usage: UsageRecord
    ) -> None:
        # Shielded so that a client disconnect cannot leave the reservation held forever.
        task = asyncio.create_task(self._write(reservation, total_tokens, usage))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        await asyncio.shield(task)

    async def _write(self, reservation: Reservation, total_tokens: int, usage: UsageRecord) -> None:
        # The provider has already done the work, so a storage failure is logged, not raised.
        if self._budget_store is not None:
            try:
                await self._budget_store.reconcile(
                    reservation.tenant_id,
                    reservation.tokens,
                    total_tokens,
                    reservation.cost,
                    usage.cost or 0.0,
                )
            except Exception:
                logger.exception("Budget reconcile failed for tenant %s", reservation.tenant_id)
        if self._ledger is not None:
            try:
                await self._ledger.record(usage)
            except Exception:
                logger.exception("Usage ledger write failed: %s", usage.model_dump_json())
