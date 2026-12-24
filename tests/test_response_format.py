import json

import httpx
import pytest
from fastapi.testclient import TestClient

from tokenrelay.api.app import create_app
from tokenrelay.cache.key import cache_key
from tokenrelay.core.providers import ProviderConfig, ProviderRegistryConfig, RouteConfig
from tokenrelay.core.schemas import ChatMessage, ChatRequest, ResponseFormat
from tokenrelay.providers.registry import ProviderRegistry
from tokenrelay.service.chat import ChatService

JSON_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "answer",
        "strict": True,
        "schema": {"type": "object", "properties": {"a": {"enum": ["x", None], "default": None}}},
    },
}


@pytest.fixture
def outbound(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Capture the JSON body of each call the real adapter makes."""
    bodies: list[dict[str, object]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        if body["stream"]:
            event = {"id": "1", "model": "m", "choices": [{"delta": {"content": "{}"}}]}
            return httpx.Response(200, text=f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n")
        return httpx.Response(
            200,
            json={
                "id": "1",
                "model": "m",
                "choices": [{"message": {"role": "assistant", "content": "{}"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            },
        )

    client = httpx.AsyncClient

    def mocked(**kwargs: object) -> httpx.AsyncClient:
        return client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr("tokenrelay.providers.openai_compatible.httpx.AsyncClient", mocked)
    return bodies


def client() -> TestClient:
    config = ProviderRegistryConfig(
        providers={"up": ProviderConfig(name="up", base_url="http://upstream.test/v1")},
        routes={"m": RouteConfig(providers=["up"])},
    )
    return TestClient(create_app(ChatService(ProviderRegistry(config))))


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("response_format", [{"type": "json_object"}, JSON_SCHEMA])
def test_response_format_reaches_the_provider_unchanged(
    outbound: list[dict[str, object]], response_format: dict[str, object], stream: bool
) -> None:
    response = client().post(
        "/v1/chat/completions",
        json={
            "model": "m",
            "messages": [{"role": "user", "content": "hi"}],
            "response_format": response_format,
            "stream": stream,
        },
    )
    assert response.status_code == 200
    assert outbound[0]["response_format"] == response_format


def test_response_format_is_omitted_when_not_requested(outbound: list[dict[str, object]]) -> None:
    body = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    client().post("/v1/chat/completions", json=body)
    assert "response_format" not in outbound[0]


def test_json_schema_type_without_a_schema_is_rejected() -> None:
    response = client().post(
        "/v1/chat/completions",
        json={
            "model": "m",
            "messages": [{"role": "user", "content": "hi"}],
            "response_format": {"type": "json_schema"},
        },
    )
    assert response.status_code == 422


def test_response_format_is_part_of_the_exact_cache_key() -> None:
    request = ChatRequest(model="m", messages=[ChatMessage(role="user", content="hi")])
    formats = [None, {"type": "json_object"}, JSON_SCHEMA]
    keys = {
        cache_key(
            request.model_copy(
                update={"response_format": item and ResponseFormat.model_validate(item)}
            )
        )
        for item in formats
    }
    assert len(keys) == 3
