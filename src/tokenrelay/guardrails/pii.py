import json
import re
from collections.abc import AsyncGenerator
from contextlib import aclosing

from tokenrelay.core.schemas import (
    ChatRequest,
    ChatResponse,
    ChatStreamChoice,
    ChatStreamChunk,
    ChatStreamDelta,
    TextContentPart,
    ToolCallDelta,
    ToolFunctionDelta,
)

_EMAIL = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
_SSN = r"\b\d{3}-\d{2}-\d{4}\b"
_PREFIXED_KEY = r"sk-[A-Za-z0-9_-]{8,}|AIza[A-Za-z0-9_-]{20,}"

_SENSITIVE = re.compile(
    rf"(?P<EMAIL>{_EMAIL})|(?P<SSN>{_SSN})|(?P<API_KEY>\b(?:{_PREFIXED_KEY}|[A-Za-z0-9]{{32,}})\b)"
)
# Any long alphanumeric run counts as a key in free text. In URLs and JSON schemas the
# same rule would break signed links and long property names, so it is left out there.
_SENSITIVE_STRUCTURED = re.compile(
    rf"(?P<EMAIL>{_EMAIL})|(?P<SSN>{_SSN})|(?P<API_KEY>\b(?:{_PREFIXED_KEY})\b)"
)
_PLACEHOLDER = re.compile(r"\[REDACTED_(?:EMAIL|SSN|API_KEY)_\d+\]")
_JSON_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')

# (choice index, tool call index); the tool call index is None for message content.
_Channel = tuple[int, int | None]


class Redaction:
    """A redacted request and the values it hides. Lives only as long as the request."""

    def __init__(self, request: ChatRequest, originals: dict[str, str]) -> None:
        self.request = request
        self._originals = originals
        response_format = request.response_format
        self._json_mode = response_format is not None and response_format.type != "text"

    def restore_response(self, response: ChatResponse) -> ChatResponse:
        if not self._originals:
            return response
        restored = response.model_copy(deep=True)
        for choice in restored.choices:
            message = choice.message
            if isinstance(message.content, str):
                message.content = self._restore_content(message.content)
            elif message.content is not None:
                for part in message.content:
                    if isinstance(part, TextContentPart):
                        part.text = self._restore_content(part.text)
            for call in message.tool_calls or []:
                call.function.arguments = self._restore(call.function.arguments, in_json=True)
        return restored

    async def restore_stream(
        self, chunks: AsyncGenerator[ChatStreamChunk, None]
    ) -> AsyncGenerator[ChatStreamChunk, None]:
        # Text that may be the start of a placeholder is held until the next chunk settles it.
        held: dict[_Channel, str] = {}
        last: ChatStreamChunk | None = None
        async with aclosing(chunks):
            async for chunk in chunks:
                if self._originals:
                    chunk = chunk.model_copy(deep=True)
                    for choice in chunk.choices:
                        self._restore_choice(choice, held)
                last = chunk
                yield chunk
        if held and last is not None:
            trailing = [
                ChatStreamChoice(index=index, delta=ChatStreamDelta())
                for index in sorted({channel[0] for channel in held})
            ]
            for choice in trailing:
                self._release(choice, held)
            yield last.model_copy(update={"choices": trailing})

    def _restore_choice(self, choice: ChatStreamChoice, held: dict[_Channel, str]) -> None:
        delta = choice.delta
        if delta.content is not None:
            delta.content = self._feed(
                held, (choice.index, None), delta.content, in_json=self._json_mode
            )
        for position, call in enumerate(delta.tool_calls or []):
            if call.function is not None and call.function.arguments is not None:
                index = position if call.index is None else call.index
                call.function.arguments = self._feed(
                    held, (choice.index, index), call.function.arguments, in_json=True
                )
        if choice.finish_reason is not None:
            self._release(choice, held)

    def _feed(
        self, held: dict[_Channel, str], channel: _Channel, text: str, *, in_json: bool
    ) -> str:
        text = held.pop(channel, "") + text
        tail_start = 0
        for match in _PLACEHOLDER.finditer(text):
            tail_start = match.end()
        bracket = text.rfind("[", tail_start)
        if bracket >= 0 and any(key.startswith(text[bracket:]) for key in self._originals):
            held[channel] = text[bracket:]
            text = text[:bracket]
        return self._restore(text, in_json=in_json)

    @staticmethod
    def _release(choice: ChatStreamChoice, held: dict[_Channel, str]) -> None:
        """Emit held text as it is: the stream ended before it became a placeholder."""
        delta = choice.delta
        for channel in [channel for channel in held if channel[0] == choice.index]:
            text = held.pop(channel)
            if channel[1] is None:
                delta.content = (delta.content or "") + text
                continue
            for position, call in enumerate(delta.tool_calls or []):
                index = position if call.index is None else call.index
                if index == channel[1] and call.function is not None:
                    call.function.arguments = (call.function.arguments or "") + text
                    break
            else:
                fragment = ToolCallDelta(
                    index=channel[1], function=ToolFunctionDelta(arguments=text)
                )
                delta.tool_calls = [*(delta.tool_calls or []), fragment]

    def _restore_content(self, text: str) -> str:
        return self._restore(text, in_json=self._json_mode or _is_json_container(text))

    def _restore(self, text: str, *, in_json: bool) -> str:
        def original(match: re.Match[str]) -> str:
            value = self._originals.get(match.group())
            if value is None:
                return match.group()
            return json.dumps(value, ensure_ascii=False)[1:-1] if in_json else value

        return _PLACEHOLDER.sub(original, text)


class PiiRedactor:
    """Replaces emails, SSNs, and API keys with numbered placeholders."""

    def redact(self, request: ChatRequest) -> Redaction:
        return _RequestRedactor(request).run()


class _RequestRedactor:
    def __init__(self, request: ChatRequest) -> None:
        self._source = request
        self._placeholders: dict[tuple[str, str], str] = {}
        self._counters: dict[str, int] = {}
        self._reserved: set[str] | None = None

    def run(self) -> Redaction:
        # `user` holds the tenant ID, which isolates cache entries, so it is not redacted.
        request = self._source.model_copy(deep=True)
        for message in request.messages:
            if isinstance(message.content, str):
                message.content = self._text(message.content)
            elif message.content is not None:
                for part in message.content:
                    if isinstance(part, TextContentPart):
                        part.text = self._text(part.text)
                    elif not part.image_url.url.startswith("data:"):
                        part.image_url.url = self._structured_text(part.image_url.url)
            if message.name is not None:
                message.name = self._text(message.name)
            for call in message.tool_calls or []:
                call.function.arguments = self._text(call.function.arguments)
        for tool in request.tools or []:
            if tool.function.description is not None:
                tool.function.description = self._text(tool.function.description)
            if tool.function.parameters is not None:
                tool.function.parameters = self._mapping(tool.function.parameters)
        if request.response_format is not None and request.response_format.json_schema is not None:
            request.response_format.json_schema = self._mapping(request.response_format.json_schema)
        if isinstance(request.stop, str):
            request.stop = self._text(request.stop)
        elif request.stop is not None:
            request.stop = [self._text(item) for item in request.stop]
        originals = {placeholder: value for (_, value), placeholder in self._placeholders.items()}
        return Redaction(request, originals)

    def _text(self, text: str) -> str:
        # Matching raw JSON text would swallow the "n" of an escaped newline before an
        # email and leave an invalid escape behind, so string literals are decoded first.
        if _is_json_container(text):
            return _JSON_STRING.sub(self._json_literal, text)
        return _SENSITIVE.sub(self._replace, text)

    def _json_literal(self, match: re.Match[str]) -> str:
        value = json.loads(match.group())
        redacted = self._text(value)
        return match.group() if redacted == value else json.dumps(redacted)

    def _structured_text(self, text: str) -> str:
        return _SENSITIVE_STRUCTURED.sub(self._replace, text)

    def _mapping(self, value: dict[str, object]) -> dict[str, object]:
        return {
            self._structured_text(key): (
                self._text(item)
                if key == "description" and isinstance(item, str)
                else self._structure(item)
            )
            for key, item in value.items()
        }

    def _structure(self, value: object) -> object:
        if isinstance(value, str):
            return self._structured_text(value)
        if isinstance(value, list):
            return [self._structure(item) for item in value]
        if isinstance(value, dict):
            return self._mapping(value)
        return value

    def _replace(self, match: re.Match[str]) -> str:
        kind = str(match.lastgroup)
        key = (kind, match.group())
        if key not in self._placeholders:
            self._placeholders[key] = self._next_placeholder(kind)
        return self._placeholders[key]

    def _next_placeholder(self, kind: str) -> str:
        # Skip numbers the caller already used literally, so restoring cannot touch them.
        if self._reserved is None:
            self._reserved = set(_PLACEHOLDER.findall(self._source.model_dump_json()))
        while True:
            self._counters[kind] = self._counters.get(kind, 0) + 1
            placeholder = f"[REDACTED_{kind}_{self._counters[kind]}]"
            if placeholder not in self._reserved:
                return placeholder


def _is_json_container(text: str) -> bool:
    if not text.lstrip().startswith(("{", "[")):
        return False
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True
