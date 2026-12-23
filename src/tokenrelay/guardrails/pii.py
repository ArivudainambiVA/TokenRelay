import copy
import re

from tokenrelay.core.schemas import ChatRequest


class PiiRedactor:
    def __init__(self) -> None:
        self.email = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
        self.ssn = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
        self.api_key = re.compile(
            r"\b(?:sk-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}|"
            r"[A-Za-z0-9]{32,})\b"
        )

    def redact(self, request: ChatRequest) -> ChatRequest:
        redacted = copy.deepcopy(request)
        for message in redacted.messages:
            if isinstance(message.content, str):
                message.content = self._redact_text(message.content)
            elif isinstance(message.content, list):
                for part in message.content:
                    if hasattr(part, "text"):
                        part.text = self._redact_text(part.text)
            if message.tool_calls:
                for tool_call in message.tool_calls:
                    tool_call.function.arguments = self._redact_text(tool_call.function.arguments)
        return redacted

    def _redact_text(self, text: str) -> str:
        text = self.email.sub("[REDACTED_EMAIL]", text)
        text = self.ssn.sub("[REDACTED_SSN]", text)
        text = self.api_key.sub("[REDACTED_API_KEY]", text)
        return text
