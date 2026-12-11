import logging
from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Span, Status, StatusCode

from app.core.config import Settings
from app.llm.base import Usage

logger = logging.getLogger(__name__)
_tracer = trace.get_tracer("support-agent")


def setup_tracing(settings: Settings) -> None:
    """Export spans via OTLP/HTTP; endpoint and headers come from standard OTEL_* env vars."""
    if not settings.otel_enabled:
        return
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    provider = TracerProvider(resource=Resource.create({"service.name": "support-agent"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)


def start_turn(**attrs: Any) -> tuple[Span, Any]:
    """Root span per user turn. Children are parented explicitly, not via current context,
    because the agent is an async generator and context vars do not survive its yields."""
    root = _tracer.start_span("agent.turn", attributes=attrs)
    return root, trace.set_span_in_context(root)


def trace_id_of(root: Span) -> str | None:
    ctx = root.get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


@contextmanager
def span(name: str, parent: Any = None, **attrs: Any) -> Generator[Span, None, None]:
    with _tracer.start_as_current_span(name, context=parent, attributes=attrs) as s:
        try:
            yield s
        except Exception as exc:
            s.record_exception(exc)
            s.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise


def record_usage(s: Span, usage: Usage) -> None:
    s.set_attribute("llm.tokens.prompt", usage.prompt_tokens)
    s.set_attribute("llm.tokens.completion", usage.completion_tokens)
