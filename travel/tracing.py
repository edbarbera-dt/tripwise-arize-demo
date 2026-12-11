"""Arize AX tracing for the travel planner (optional).

OpenInference's LangChainInstrumentor captures the whole LangGraph run: supervisor,
each specialist agent, tool calls (RAG retrieval, weather, Tavily) and every LLM call.
external_call() adds a child span for every request to a third-party API, so they are easy
to filter in Arize (tag "external-api", attribute external.service).
If ARIZE_SPACE_ID / ARIZE_API_KEY are not set, the app runs untraced.
"""

import json
import os
from contextlib import contextmanager

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from travel.config import PROJECT_NAME, load_env

EXTERNAL_TAG = "external-api"

_provider = None


def setup_tracing(project_name: str = PROJECT_NAME):
    global _provider
    if _provider is not None:
        return _provider
    load_env()
    if not (os.environ.get("ARIZE_SPACE_ID") and os.environ.get("ARIZE_API_KEY")):
        print("[tracing] ARIZE_SPACE_ID/ARIZE_API_KEY not set; running without tracing.")
        return None

    from arize.otel import Endpoint, register
    from openinference.instrumentation.langchain import LangChainInstrumentor

    # Our Arize space is in the EU region; set ARIZE_REGION=us for the default endpoint.
    endpoint = Endpoint.ARIZE if os.environ.get("ARIZE_REGION", "eu").lower() == "us" else Endpoint.ARIZE_EUROPE
    _provider = register(
        space_id=os.environ["ARIZE_SPACE_ID"],
        api_key=os.environ["ARIZE_API_KEY"],
        project_name=project_name,
        endpoint=endpoint,
    )
    LangChainInstrumentor().instrument(tracer_provider=_provider)
    return _provider


def shutdown_tracing() -> None:
    if _provider is not None:
        _provider.force_flush()
        _provider.shutdown()


def _langchain_parent():
    """The LangChain span of the tool being run. The instrumentor does not make its spans
    the current OTel span, so without this our spans would become separate root traces."""
    try:
        from openinference.instrumentation.langchain import get_current_span

        span = get_current_span()
    except Exception:
        return None
    return trace.set_span_in_context(span) if span else None


@contextmanager
def external_call(service: str, operation: str, inputs: dict, *, billable: bool):
    """Span for one call to a third-party API, nested under the calling tool span.

    service:   "Tavily", "SerpAPI", "Open-Meteo"
    operation: e.g. "search", "google_flights", "forecast"
    billable:  whether the call uses paid credits / free-tier quota
    """
    slug = service.lower().replace("-", "")
    attributes = {
        "openinference.span.kind": "TOOL",
        "tool.name": f"{slug}.{operation}",
        "external.service": service,
        "external.operation": operation,
        "external.billable": billable,
        "tag.tags": [EXTERNAL_TAG, slug],
        "metadata": json.dumps({"external_service": service, "external_operation": operation}),
        "input.value": json.dumps(inputs, default=str),
        "input.mime_type": "application/json",
    }
    tracer = trace.get_tracer("travel.external")
    with tracer.start_as_current_span(
        f"{service} {operation}", context=_langchain_parent(), attributes=attributes
    ) as span:
        from travel.faults import external_call_faults

        external_call_faults(span, service, operation)  # no-op unless fault injection is on
        yield span
        # An exception skips this line; the tracer then marks the span ERROR on its own.
        span.set_status(Status(StatusCode.OK))


def record_output(span: Span, output: str, **attributes) -> None:
    """Attach the call's (JSON) output plus extra external.* attributes, e.g. result_count."""
    span.set_attribute("output.value", output)
    span.set_attribute("output.mime_type", "application/json")
    for key, value in attributes.items():
        if value is not None:
            span.set_attribute(f"external.{key}", value)
