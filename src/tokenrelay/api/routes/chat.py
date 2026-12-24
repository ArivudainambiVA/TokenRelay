import json
from collections.abc import AsyncGenerator, AsyncIterator
from typing import cast

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.governance import UsageStatus
from tokenrelay.core.ports import KeyStore, RateLimiter
from tokenrelay.core.schemas import ChatRequest, ChatResponse, ChatStreamChunk
from tokenrelay.service.accounting import Reservation, UsageAccountant
from tokenrelay.service.chat import ChatService

router = APIRouter()


def _error(status_code: int, message: str, error_type: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"error": {"message": message, "type": error_type}},
    )


def _virtual_key(request: Request) -> str:
    secret = request.headers.get("x-api-key")
    if secret is not None:
        return secret
    authorization = request.headers.get("authorization", "")
    return authorization[7:].strip() if authorization.lower().startswith("bearer ") else ""


async def _authorize(request: Request, model: str) -> str:
    """Return the tenant ID for the caller, or raise if the key or the model is refused."""
    key_store = cast(KeyStore | None, request.app.state.key_registry)
    if key_store is None:
        return "anonymous"
    principal = await key_store.resolve(_virtual_key(request))
    if principal is None:
        raise _error(401, "Invalid virtual API key", "authentication_error")
    if not principal.allows(model):
        raise _error(403, "Model is not allowed", "authorization_error")
    return principal.tenant_id


def _word_count(chunk: ChatStreamChunk) -> int:
    return sum(
        len(choice.delta.content.split()) for choice in chunk.choices if choice.delta.content
    )


async def _events(
    first_chunk: ChatStreamChunk,
    stream: AsyncGenerator[ChatStreamChunk, None],
    accountant: UsageAccountant,
    reservation: Reservation,
) -> AsyncIterator[str]:
    completion_tokens = _word_count(first_chunk)
    # Stays "cancelled" if the client disconnects, which closes this generator at a yield.
    status: UsageStatus = "cancelled"
    final_event = "data: [DONE]\n\n"
    try:
        yield f"data: {first_chunk.model_dump_json()}\n\n"
        async for chunk in stream:
            completion_tokens += _word_count(chunk)
            yield f"data: {chunk.model_dump_json()}\n\n"
        status = "completed"
    except ProviderError as exc:
        status = "failed"
        error = {"error": {"message": str(exc), "type": "provider_error"}}
        final_event = f"data: {json.dumps(error)}\n\n"
    except Exception:
        status = "failed"
        raise
    finally:
        if status == "failed":
            await accountant.settle_failure(reservation)
        else:
            await accountant.settle_stream(reservation, completion_tokens, status)
        await stream.aclose()
    yield final_event


@router.post("/v1/chat/completions", response_model=None)
async def chat_completions(
    payload: ChatRequest,
    http_request: Request,
) -> ChatResponse | Response:
    state = http_request.app.state
    service = cast(ChatService, state.chat_service)
    accountant = cast(UsageAccountant, state.accountant)
    tenant_id = await _authorize(http_request, payload.model)

    limiter = cast(RateLimiter | None, state.rate_limiter)
    if limiter is not None and not await limiter.allow(
        tenant_id, state.rate_limit_window_seconds, state.rate_limit_requests
    ):
        raise _error(429, "Rate limit exceeded", "rate_limit_error")

    payload = payload.model_copy(update={"user": tenant_id})
    reservation = await accountant.reserve(tenant_id, payload)
    if reservation is None:
        raise _error(402, "Budget exceeded", "budget_error")

    try:
        if payload.stream:
            stream = service.stream(payload)
            first_chunk = await anext(stream, None)
            if first_chunk is None:
                raise ProviderError("router", 502, "Provider returned an empty stream")
            return StreamingResponse(
                _events(first_chunk, stream, accountant, reservation),
                media_type="text/event-stream",
            )
        response = await service.chat(payload)
    except ProviderError as exc:
        await accountant.settle_failure(reservation)
        raise _error(exc.status_code or 502, str(exc), "provider_error") from exc
    except BaseException:
        await accountant.settle_failure(reservation)
        raise
    await accountant.settle_response(reservation, response)
    return response
