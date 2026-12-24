from itertools import product

import pytest
from support import ScriptedProvider, registry

from tokenrelay.cache.key import cache_key
from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.cache.semantic import LocalSemanticCache
from tokenrelay.core.schemas import ChatChoice, ChatMessage, ChatRequest, ChatResponse, Usage
from tokenrelay.guardrails.pii import PiiRedactor
from tokenrelay.service.chat import ChatService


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


# Distinct words, because repeated ones lower the whole-prompt score that used to match.
LONG_TEXT = " ".join(map("".join, product("bdfg", "aeiou", "lmnrst")))


def conversation(question: str, prefix: ChatMessage | None = None, **params: object) -> ChatRequest:
    prefix = prefix or ChatMessage(role="system", content=LONG_TEXT)
    messages = [prefix, ChatMessage(role="user", content=question)]
    return ChatRequest(model="mock-model", messages=messages, **params)


async def provider_calls(*requests: ChatRequest, enabled: bool = True) -> int:
    """Send requests through a service with a semantic cache and count the provider calls."""
    provider = ScriptedProvider()
    service = ChatService(
        registry(provider, **({"semantic_cache": True} if enabled else {})),
        semantic_cache=LocalSemanticCache(),
        redactor=PiiRedactor(),
    )
    for request in requests:
        await service.chat(request)
    return len(provider.requests)


async def test_semantic_cache_is_off_unless_the_route_enables_it() -> None:
    request = conversation("What is the meal limit?")
    assert await provider_calls(request, request, enabled=False) == 2
    assert await provider_calls(request, request) == 1


@pytest.mark.parametrize("role", ["system", "user"])
async def test_a_long_shared_prefix_does_not_cause_a_semantic_hit(role: str) -> None:
    shared = ChatMessage(role=role, content=LONG_TEXT)
    calls = await provider_calls(
        conversation("What is the meal limit?", shared),
        conversation("Who approves equipment purchases?", shared),
    )
    assert calls == 2


async def test_context_inside_the_final_message_does_not_cause_a_semantic_hit() -> None:
    calls = await provider_calls(
        conversation(f"{LONG_TEXT} What is the meal limit?"),
        conversation(f"{LONG_TEXT} Who approves equipment purchases?"),
    )
    assert calls == 2


BASE = {"temperature": 0.0, "user": "tenant-a"}
TOOL = {"function": {"name": "lookup"}}


@pytest.mark.parametrize(
    "change",
    [
        {"temperature": 1.0},
        {"max_tokens": 5},
        {"top_p": 0.5},
        {"seed": 1},
        {"stop": "x"},
        {"user": "tenant-b"},
        {"response_format": {"type": "json_object"}},
        {"tools": [TOOL]},
        {"tool_choice": "none"},
    ],
    ids=lambda change: next(iter(change)),
)
async def test_semantic_match_requires_identical_parameters(change: dict[str, object]) -> None:
    question = "What is the meal limit?"
    first = conversation(question, **BASE)
    assert await provider_calls(first, conversation(question, **BASE)) == 1
    assert await provider_calls(first, conversation(question, **{**BASE, **change})) == 2


async def test_semantic_match_requires_the_same_model_and_earlier_messages() -> None:
    cache = LocalSemanticCache()
    request = conversation("What is the meal limit?")
    await cache.set(request, response())
    assert await cache.get(request.model_copy(update={"model": "other"})) is None
    shorter = request.model_copy(update={"messages": request.messages[1:]})
    assert await cache.get(shorter) is None


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("convert 100 usd to eur", "convert 100 eur to usd"),
        ("show the travel policy for the year 2023", "show the travel policy for the year 2024"),
        ("which of these foods can I eat today", "which of these foods can't I eat today"),
        ("explain how imports work in C++", "explain how imports work in C#"),
    ],
)
async def test_small_changes_that_alter_the_meaning_do_not_match(first: str, second: str) -> None:
    cache = LocalSemanticCache(threshold=0.8)
    await cache.set(conversation(first), response())
    assert await cache.get(conversation(second)) is None


async def test_semantic_cache_ignores_requests_that_do_not_end_with_a_user_message() -> None:
    request = conversation("What is the meal limit?")
    tool_result = ChatMessage(role="tool", tool_call_id="1", content="same words")
    request.messages.append(tool_result)
    assert await provider_calls(request, request) == 2
