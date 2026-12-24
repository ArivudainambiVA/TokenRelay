import json
import logging
from collections.abc import AsyncGenerator

import pytest
from support import MODEL, ScriptedProvider, chunk, registry, reply, user

from tokenrelay.cache.memory import InMemoryCache
from tokenrelay.core.schemas import (
    ChatMessage,
    ChatRequest,
    ChatStreamChunk,
    ResponseFormat,
    ToolCall,
    ToolCallDelta,
    ToolFunction,
    ToolFunctionDelta,
)
from tokenrelay.guardrails.pii import PiiRedactor, Redaction
from tokenrelay.service.chat import ChatService

EMAIL = "john@example.com"
OTHER_EMAIL = "mary@example.org"


def ask(content: str, **params: object) -> ChatRequest:
    return ChatRequest(model=MODEL, messages=[user(content)], **params)


def redacted_text(content: str) -> str:
    return str(PiiRedactor().redact(ask(content)).request.messages[0].content)


async def streamed(redaction: Redaction, *chunks: ChatStreamChunk) -> list[ChatStreamChunk]:
    async def source() -> AsyncGenerator[ChatStreamChunk, None]:
        for item in chunks:
            yield item

    return [item async for item in redaction.restore_stream(source())]


def joined(chunks: list[ChatStreamChunk]) -> str:
    return "".join(choice.delta.content or "" for item in chunks for choice in item.choices)


def test_numbers_each_distinct_value_and_reuses_repeats() -> None:
    text = redacted_text(f"{EMAIL} {OTHER_EMAIL} {EMAIL}, SSN 123-45-6789, key sk-1234567890abcdef")
    assert text == (
        "[REDACTED_EMAIL_1] [REDACTED_EMAIL_2] [REDACTED_EMAIL_1], "
        "SSN [REDACTED_SSN_1], key [REDACTED_API_KEY_1]"
    )


def test_redacts_every_part_of_the_request_that_carries_text() -> None:
    request = ChatRequest(
        model=MODEL,
        messages=[
            ChatMessage(role="system", content=f"Contact {EMAIL}"),
            ChatMessage(
                role="user",
                name=EMAIL,
                content=[
                    {"type": "text", "text": EMAIL},
                    {"type": "image_url", "image_url": {"url": f"https://x.test/?to={EMAIL}"}},
                ],
            ),
            ChatMessage(
                role="assistant",
                tool_calls=[
                    ToolCall(
                        id="1",
                        function=ToolFunction(name="send", arguments=json.dumps({"to": EMAIL})),
                    )
                ],
            ),
            ChatMessage(role="tool", tool_call_id="1", content=json.dumps({"sent_to": EMAIL})),
        ],
        stop=[EMAIL],
        tools=[
            {
                "function": {
                    "name": "send",
                    "description": f"Not to {EMAIL}",
                    "parameters": {"properties": {"to": {"default": EMAIL}}},
                }
            }
        ],
        response_format={"type": "json_schema", "json_schema": {"schema": {"const": EMAIL}}},
    )
    assert EMAIL not in PiiRedactor().redact(request).request.model_dump_json()
    assert EMAIL in request.model_dump_json()


def test_long_names_in_schemas_and_image_data_are_left_alone() -> None:
    name = "customerAccountIdentificationNumber"
    image = "data:image/png;base64," + "A" * 64
    request = ChatRequest(
        model=MODEL,
        messages=[
            ChatMessage(role="user", content=[{"type": "image_url", "image_url": {"url": image}}])
        ],
        tools=[
            {
                "function": {
                    "name": "f",
                    "parameters": {"properties": {name: {}}, "required": [name]},
                }
            }
        ],
    )
    assert PiiRedactor().redact(request).request == request


@pytest.mark.parametrize("value", [f"hi\n{EMAIL}", json.dumps({"note": f"hi\n{EMAIL}"})])
def test_json_input_stays_valid_when_an_escape_precedes_the_value(value: str) -> None:
    text = redacted_text(json.dumps({"text": value}))
    assert json.loads(text) == {"text": value.replace(EMAIL, "[REDACTED_EMAIL_1]")}


async def test_response_restores_content_and_tool_arguments() -> None:
    def respond(request: ChatRequest):
        text = str(request.messages[-1].content)
        call = ToolCall(id="1", function=ToolFunction(name="f", arguments=json.dumps({"q": text})))
        return reply(f'He wrote "{text}"', tool_calls=[call])

    provider = ScriptedProvider(respond=respond)
    quote = f"mail {EMAIL} or {OTHER_EMAIL}"
    service = ChatService(registry(provider), redactor=PiiRedactor())
    message = (await service.chat(ask(quote))).choices[0].message
    assert message.content == f'He wrote "{quote}"'
    assert message.tool_calls is not None
    assert json.loads(message.tool_calls[0].function.arguments) == {"q": quote}
    assert EMAIL not in provider.requests[0].model_dump_json()


async def test_cache_holds_placeholders_and_restores_the_current_callers_value() -> None:
    provider = ScriptedProvider()
    cache = InMemoryCache()
    service = ChatService(registry(provider), cache=cache, redactor=PiiRedactor())

    first = await service.chat(ask(f"Write to {EMAIL}"))
    second = await service.chat(ask(f"Write to {OTHER_EMAIL}"))

    assert first.choices[0].message.content == f"Write to {EMAIL}"
    assert second.choices[0].message.content == f"Write to {OTHER_EMAIL}"
    assert (first.cached, second.cached) == (False, True)
    assert len(provider.requests) == 1
    stored = [response.model_dump_json() for response, _ in cache._values.values()]
    assert "[REDACTED_EMAIL_1]" in stored[0]
    assert EMAIL not in stored[0]


async def test_raw_values_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    service = ChatService(registry(ScriptedProvider()), redactor=PiiRedactor())
    await service.chat(ask(EMAIL))
    assert caplog.records
    assert EMAIL not in caplog.text
    assert EMAIL not in repr(PiiRedactor().redact(ask(EMAIL)))


async def test_placeholder_text_from_the_caller_is_not_replaced() -> None:
    content = f"[REDACTED_EMAIL_1] then {EMAIL}"
    provider = ScriptedProvider()
    service = ChatService(registry(provider), redactor=PiiRedactor())
    response = await service.chat(ask(content))
    assert provider.requests[0].messages[0].content == "[REDACTED_EMAIL_1] then [REDACTED_EMAIL_2]"
    assert response.choices[0].message.content == content


@pytest.mark.parametrize("size", [1, 2, 7, 18])
async def test_stream_restores_placeholders_split_across_chunks(size: int) -> None:
    content = f"a[0] [REDACTED {EMAIL}, {OTHER_EMAIL}[x"
    redaction = PiiRedactor().redact(ask(content))
    sent = str(redaction.request.messages[0].content)
    pieces = [chunk(sent[i : i + size]) for i in range(0, len(sent), size)]
    assert joined(await streamed(redaction, *pieces, chunk(finish="stop"))) == content


async def test_stream_does_not_delay_text_that_cannot_be_a_placeholder() -> None:
    redaction = PiiRedactor().redact(ask(EMAIL))
    result = await streamed(redaction, chunk("list[0] "), chunk("next"))
    assert [item.choices[0].delta.content for item in result] == ["list[0] ", "next"]


@pytest.mark.parametrize("finish", ["stop", None])
async def test_stream_releases_an_unfinished_placeholder_at_the_end(finish: str | None) -> None:
    redaction = PiiRedactor().redact(ask(EMAIL))
    assert joined(await streamed(redaction, chunk("x [REDACTED_EM", finish))) == "x [REDACTED_EM"


async def test_stream_restores_split_tool_arguments_per_call() -> None:
    redaction = PiiRedactor().redact(ask(f"{EMAIL} {OTHER_EMAIL}"))

    def part(index: int, arguments: str) -> ToolCallDelta:
        return ToolCallDelta(index=index, function=ToolFunctionDelta(arguments=arguments))

    result = await streamed(
        redaction,
        chunk(tool_calls=[part(0, '{"to":"[REDACTED_'), part(1, '{"to":"[REDACTED_EMAIL')]),
        chunk(tool_calls=[part(1, '_2]"}'), part(0, 'EMAIL_1]"}')]),
        chunk(finish="tool_calls"),
    )
    arguments = {0: "", 1: ""}
    for item in result:
        for call in item.choices[0].delta.tool_calls or []:
            arguments[call.index] += call.function.arguments
    assert json.loads(arguments[0]) == {"to": EMAIL}
    assert json.loads(arguments[1]) == {"to": OTHER_EMAIL}


async def test_restored_values_are_escaped_inside_json_only() -> None:
    # No current pattern matches a quote, so the mapping is built by hand.
    value = 'a"b\\c'
    originals = {"[REDACTED_EMAIL_1]": value}
    document = '{"v":"[REDACTED_EMAIL_1]"}'
    plain = Redaction(ask("x"), originals)
    json_mode = Redaction(ask("x", response_format=ResponseFormat(type="json_object")), originals)

    call = ToolCall(id="1", function=ToolFunction(name="f", arguments=document))
    message = plain.restore_response(reply(document, tool_calls=[call])).choices[0].message
    assert json.loads(str(message.content)) == {"v": value}
    assert message.tool_calls is not None
    assert json.loads(message.tool_calls[0].function.arguments) == {"v": value}

    prose = plain.restore_response(reply("[REDACTED_EMAIL_1]")).choices[0].message
    assert prose.content == value
    streamed_json = joined(await streamed(json_mode, chunk(document[:12]), chunk(document[12:])))
    assert json.loads(streamed_json) == {"v": value}
