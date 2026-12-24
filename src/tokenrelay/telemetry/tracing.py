from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode

from tokenrelay.core.errors import ProviderError

tracer = trace.get_tracer("tokenrelay")


def build_tracer_provider(endpoint: str) -> TracerProvider:
    """Build a provider that exports over OTLP/HTTP. `endpoint` is the collector's base URL."""
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    provider = TracerProvider(resource=Resource.create({"service.name": "tokenrelay"}))
    exporter = OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def configure_tracing(endpoint: str) -> TracerProvider | None:
    """Turn on trace export. With no endpoint, OpenTelemetry's no-op tracer stays in place."""
    if not endpoint:
        return None
    provider = build_tracer_provider(endpoint)
    trace.set_tracer_provider(provider)
    return provider


def mark_failed(span: Span, error: Exception) -> None:
    """Record the kind of failure only. Provider error messages can echo prompt text."""
    span.set_status(Status(StatusCode.ERROR))
    span.set_attribute("error.type", type(error).__name__)
    if isinstance(error, ProviderError):
        span.set_attribute("tokenrelay.error.provider", error.provider)
        if error.status_code is not None:
            span.set_attribute("tokenrelay.error.status_code", error.status_code)
