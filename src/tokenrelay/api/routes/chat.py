import json
from collections.abc import AsyncIterator
from typing import cast

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.ports import RateLimiter
from tokenrelay.core.schemas import ChatRequest, ChatResponse
from tokenrelay.governance.budgets import InMemoryBudgetStore
from tokenrelay.governance.keys import VirtualKeyRegistry
from tokenrelay.service.chat import ChatService

router = APIRouter()


def _estimate_request_cost(
    pricing: dict[str, dict[str, object]] | None,
    model: str,
    prompt_tokens: int,
) -> float:
    if pricing is None:
        return 0.0
    model_pricing = pricing.get(model)
    if model_pricing is None:
        return 0.0
    prompt_rate = float(str(model_pricing.get("cost_per_prompt_token", 0)))
    return prompt_tokens * prompt_rate


def _estimate_stream_cost(
    pricing: dict[str, dict[str, object]] | None,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    if pricing is None:
        return 0.0
    model_pricing = pricing.get(model)
    if model_pricing is None:
        return 0.0
    prompt_rate = float(str(model_pricing.get("cost_per_prompt_token", 0)))
    completion_rate = float(str(model_pricing.get("cost_per_completion_token", 0)))
    return prompt_tokens * prompt_rate + completion_tokens * completion_rate


@router.post("/v1/chat/completions", response_model=None)
async def chat_completions(
    payload: ChatRequest,
    http_request: Request,
) -> ChatResponse | Response:
    service = cast(ChatService, http_request.app.state.chat_service)
    key_registry = cast(
        VirtualKeyRegistry | None,
        getattr(http_request.app.state, "key_registry", None),
    )
    tenant_id = "anonymous"
    if key_registry is not None:
        secret = http_request.headers.get("x-api-key")
        if secret is None:
            authorization = http_request.headers.get("authorization")
            if authorization and authorization.lower().startswith("bearer "):
                secret = authorization[7:].strip()
        authenticated_tenant = key_registry.authenticate(secret or "")
        if authenticated_tenant is None:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": {"message": "Invalid virtual API key", "type": "authentication_error"}
                },
            )
        tenant_id = authenticated_tenant
        if not key_registry.model_allowed(tenant_id, payload.model):
            raise HTTPException(
                status_code=403,
                detail={
                    "error": {"message": "Model is not allowed", "type": "authorization_error"}
                },
            )

    limiter = cast(
        RateLimiter | None,
        getattr(http_request.app.state, "rate_limiter", None),
    )
    if limiter is not None:
        allowed = await limiter.allow(
            tenant_id,
            http_request.app.state.rate_limit_window_seconds,
            http_request.app.state.rate_limit_requests,
        )
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail={"error": {"message": "Rate limit exceeded", "type": "rate_limit_error"}},
            )

    budget_store = cast(
        InMemoryBudgetStore | None,
        getattr(http_request.app.state, "budget_store", None),
    )
    payload = payload.model_copy(update={"user": tenant_id})
    estimated_tokens = sum(len(str(message.content).split()) + 1 for message in payload.messages)
    estimated_cost = _estimate_request_cost(
        http_request.app.state.pricing,
        payload.model,
        estimated_tokens,
    )
    if budget_store is not None and not await budget_store.reserve(
        tenant_id,
        estimated_tokens,
        estimated_cost,
    ):
        raise HTTPException(
            status_code=402,
            detail={"error": {"message": "Budget exceeded", "type": "budget_error"}},
        )
    try:
        if payload.stream:
            stream = service.stream(payload)
            try:
                first_chunk = await anext(stream)
            except ProviderError as exc:
                if budget_store is not None:
                    await budget_store.reconcile(
                        tenant_id,
                        estimated_tokens,
                        0,
                        estimated_cost,
                        0.0,
                    )
                preflight_status = exc.status_code or 502
                raise HTTPException(
                    status_code=preflight_status,
                    detail={"error": {"message": str(exc), "type": "provider_error"}},
                ) from exc

            async def events() -> AsyncIterator[str]:
                completion_words = 0
                try:
                    for chunk in (first_chunk,):
                        yield f"data: {chunk.model_dump_json()}\n\n"
                        for choice in chunk.choices:
                            if choice.delta.content:
                                completion_words += len(choice.delta.content.split())
                    async for chunk in stream:
                        yield f"data: {chunk.model_dump_json()}\n\n"
                        for choice in chunk.choices:
                            if choice.delta.content:
                                completion_words += len(choice.delta.content.split())
                    if budget_store is not None:
                        completion_tokens = completion_words
                        actual_tokens = estimated_tokens + completion_tokens
                        actual_cost = _estimate_stream_cost(
                            http_request.app.state.pricing,
                            payload.model,
                            estimated_tokens,
                            completion_tokens,
                        )
                        await budget_store.reconcile(
                            tenant_id,
                            estimated_tokens,
                            actual_tokens,
                            estimated_cost,
                            actual_cost,
                        )
                    yield "data: [DONE]\n\n"
                except ProviderError as exc:
                    if budget_store is not None:
                        await budget_store.reconcile(
                            tenant_id,
                            estimated_tokens,
                            0,
                            estimated_cost,
                            0.0,
                        )
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "error": {
                                    "message": str(exc),
                                    "type": "provider_error",
                                }
                            }
                        )
                        + "\n\n"
                    )

            return StreamingResponse(events(), media_type="text/event-stream")

        response = await service.chat(payload)
        if budget_store is not None:
            actual_tokens = response.usage.total_tokens
            actual_cost = response.cost or 0.0
            await budget_store.reconcile(
                tenant_id,
                estimated_tokens,
                actual_tokens,
                estimated_cost,
                actual_cost,
            )
        return response
    except ProviderError as exc:
        if budget_store is not None and not payload.stream:
            await budget_store.reconcile(
                tenant_id,
                estimated_tokens,
                0,
                estimated_cost,
                0.0,
            )
        status_code: int = exc.status_code or 502
        if status_code == 404:
            status_code = 404
        raise HTTPException(
            status_code=status_code,
            detail={"error": {"message": str(exc), "type": "provider_error"}},
        ) from exc
