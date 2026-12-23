from fastapi.testclient import TestClient

from tokenrelay.api.app import create_app
from tokenrelay.core.providers import ProviderConfig, ProviderRegistryConfig, RouteConfig
from tokenrelay.core.schemas import ChatMessage, ChatRequest
from tokenrelay.providers.mock import MockProvider
from tokenrelay.providers.registry import ProviderRegistry
from tokenrelay.service.chat import ChatService


def make_client() -> TestClient:
    config = ProviderRegistryConfig(
        providers={
            "mock": ProviderConfig(
                name="mock",
                protocol="mock",
                base_url="http://mock.local",
            )
        },
        routes={"mock-model": RouteConfig(providers=["mock"])},
    )
    app = create_app(ChatService(ProviderRegistry(config)))
    return TestClient(app)


def test_chat_completions_end_to_end() -> None:
    response = make_client().post(
        "/v1/chat/completions",
        json={
            "model": "mock-model",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["object"] == "chat.completion"
    assert payload["choices"][0]["message"]["content"] == "This is a mock response."


def test_streaming_chat_completions() -> None:
    response = make_client().post(
        "/v1/chat/completions",
        json={
            "model": "mock-model",
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
        },
    )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert "data: [DONE]" in response.text
    assert "chat.completion.chunk" in response.text


def test_unknown_model_returns_not_found() -> None:
    response = make_client().post(
        "/v1/chat/completions",
        json={
            "model": "unknown-model",
            "messages": [{"role": "user", "content": "hello"}],
        },
    )

    assert response.status_code == 404
    assert "provider_error" in response.text


def test_text_and_tool_content_schema() -> None:
    request = ChatRequest(
        model="mock-model",
        messages=[
            ChatMessage(role="system", content="You are helpful"),
            ChatMessage(
                role="user",
                content=[{"type": "text", "text": "Describe this"}],
            ),
        ],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "lookup",
                    "parameters": {"type": "object", "properties": {}},
                },
            }
        ],
    )

    assert request.messages[1].content is not None
    assert request.tools is not None


async def test_resilient_service_falls_back_after_503() -> None:
    config = ProviderRegistryConfig(
        providers={
            "primary": ProviderConfig(
                name="primary",
                protocol="mock",
                base_url="http://mock.local",
            ),
            "fallback": ProviderConfig(
                name="fallback",
                protocol="mock",
                base_url="http://mock.local",
            ),
        },
        routes={"mock-model": RouteConfig(providers=["primary", "fallback"])},
    )
    registry = ProviderRegistry(config)
    primary = MockProvider(status_code=503)
    primary.name = "primary"
    fallback = MockProvider()
    fallback.name = "fallback"
    registry._providers = {"primary": primary, "fallback": fallback}
    service = ChatService(registry)
    response = await service.chat(
        ChatRequest(
            model="mock-model",
            messages=[ChatMessage(role="user", content="hello")],
        )
    )
    assert response.choices[0].message.content == "This is a mock response."
