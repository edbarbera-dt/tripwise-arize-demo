"""Arize AX tracing for the travel planner (optional).

OpenInference's LangChainInstrumentor captures the whole LangGraph run: supervisor,
each specialist agent, tool calls (RAG retrieval, weather, Tavily) and every LLM call.
If ARIZE_SPACE_ID / ARIZE_API_KEY are not set, the app runs untraced.
"""

import os

from travel.config import PROJECT_NAME, load_env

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
