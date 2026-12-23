import pytest
from pydantic import ValidationError

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.schemas import ChatMessage, ChatRequest


def test_rate_limit_and_server_errors_are_retryable() -> None:
    assert ProviderError("p", 429, "rate limited").retryable
    assert ProviderError("p", 503, "unavailable").retryable


def test_connection_failures_are_retryable() -> None:
    assert ProviderError("p", None, "connection reset").retryable


def test_client_errors_are_not_retryable() -> None:
    assert not ProviderError("p", 400, "bad request").retryable


def test_request_requires_at_least_one_message() -> None:
    with pytest.raises(ValidationError):
        ChatRequest(model="m", messages=[])


def test_request_accepts_a_valid_message() -> None:
    request = ChatRequest(model="m", messages=[ChatMessage(role="user", content="hi")])
    assert request.stream is False
