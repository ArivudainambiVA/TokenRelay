from tokenrelay.cache.key import cache_key
from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.cache.semantic import LocalSemanticCache
from tokenrelay.core.schemas import ChatChoice, ChatMessage, ChatRequest, ChatResponse, Usage


def response(model: str = "mock-model") -> ChatResponse:
    return ChatResponse(
        id="test",
        model=model,
        choices=[
            ChatChoice(
                message=ChatMessage(role="assistant", content="hello"),
            )
        ],
        usage=Usage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
    )


async def test_exact_cache_key_is_deterministic() -> None:
    request = ChatRequest(
        model="mock-model",
        messages=[ChatMessage(role="user", content="hello")],
    )
    assert cache_key(request) == cache_key(request.model_copy(deep=True))


async def test_in_memory_cache_round_trip() -> None:
    cache = InMemoryCache()
    await cache.set("key", response(), ttl_seconds=60)
    assert (await cache.get("key")) is not None


async def test_semantic_cache_finds_normalized_match() -> None:
    cache = LocalSemanticCache(threshold=0.80)
    original = ChatRequest(
        model="mock-model",
        messages=[ChatMessage(role="user", content="Explain Python imports")],
    )
    await cache.set(original, response())
    match = await cache.get(
        ChatRequest(
            model="mock-model",
            messages=[ChatMessage(role="user", content="Explain Python import behavior")],
        )
    )
    assert match is not None
