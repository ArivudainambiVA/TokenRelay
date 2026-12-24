import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from support import MODEL, ScriptedProvider, chunk, registry, user

from tokenrelay.core.errors import ProviderError
from tokenrelay.core.schemas import ChatRequest
from tokenrelay.service.chat import ChatService
from tokenrelay.telemetry.tracing import build_tracer_provider, configure_tracing

PROMPT = "a private question"


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> InMemorySpanExporter:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr("tokenrelay.service.chat.tracer", provider.get_tracer("test"))
    return exporter


def test_tracing_stays_off_without_an_endpoint() -> None:
    before = trace.get_tracer_provider()
    assert configure_tracing("") is None
    assert trace.get_tracer_provider() is before


async def test_spans_carry_metadata_but_no_prompt_text(spans: InMemorySpanExporter) -> None:
    def rejected(request: ChatRequest):
        raise ProviderError("mock", 400, f"cannot process: {request.messages[0].content}")

    request = ChatRequest(model=MODEL, messages=[user(PROMPT)])
    await ChatService(registry(ScriptedProvider())).chat(request)
    streaming = ScriptedProvider(stream=lambda _: iter([chunk(PROMPT)]))
    async for _ in ChatService(registry(streaming)).stream(request):
        pass
    with pytest.raises(ProviderError):
        await ChatService(registry(ScriptedProvider(respond=rejected))).chat(request)
    with pytest.raises(ProviderError):
        await anext(ChatService(registry(ScriptedProvider(stream=rejected))).stream(request))

    finished = spans.get_finished_spans()
    assert [span.name for span in finished] == ["tokenrelay.chat", "tokenrelay.stream"] * 2
    assert not any(PROMPT in span.to_json() for span in finished)
    assert finished[0].attributes["llm.provider"] == "mock"
    assert finished[2].attributes["tokenrelay.error.status_code"] == 400
    assert not finished[2].status.is_ok


def test_spans_are_posted_to_the_configured_collector() -> None:
    received: list[tuple[str, bytes]] = []

    class Collector(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            received.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Collector)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        provider = build_tracer_provider(f"http://127.0.0.1:{server.server_port}/")
        provider.get_tracer("test").start_span("exported-span").end()
        assert provider.force_flush()
        provider.shutdown()
    finally:
        server.shutdown()
        server.server_close()
    ((path, body),) = received
    assert path == "/v1/traces"
    assert b"exported-span" in body
    assert b"tokenrelay" in body
