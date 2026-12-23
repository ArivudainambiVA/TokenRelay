from tokenrelay.core.schemas import ChatMessage, ChatRequest
from tokenrelay.guardrails.pii import PiiRedactor


def test_redacts_email_ssn_and_api_key() -> None:
    request = ChatRequest(
        model="mock-model",
        messages=[
            ChatMessage(
                role="user",
                content="Email john@example.com, SSN 123-45-6789, key sk-1234567890abcdef",
            )
        ],
    )
    redacted = PiiRedactor().redact(request)
    content = redacted.messages[0].content
    assert isinstance(content, str)
    assert "[REDACTED_EMAIL]" in content
    assert "[REDACTED_SSN]" in content
    assert "[REDACTED_API_KEY]" in content
    assert "john@example.com" not in content
