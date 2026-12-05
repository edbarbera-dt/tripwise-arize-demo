"""Shared env loading + Arize AX tracing setup."""

import os
from pathlib import Path

from arize.otel import Endpoint, register
from openinference.instrumentation.openai import OpenAIInstrumentor

ROOT = Path(__file__).parent
PROJECT_NAME = "arize-phoenix-1"
MODEL = "nvidia/nemotron-3.5-lightning-free"
GATEWAY_BASE_URL = "https://ai-gateway.vercel.sh/v1"


def load_env() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def require_env(*names: str) -> None:
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        raise SystemExit(f"Missing in .env: {', '.join(missing)}")


def setup_tracing(project_name: str = PROJECT_NAME, verbose: bool = False):
    """Register the AX tracer provider and auto-instrument the OpenAI SDK."""
    load_env()
    require_env("ARIZE_SPACE_ID", "ARIZE_API_KEY")
    # Our Arize space is in the EU region; set ARIZE_REGION=us for the default endpoint.
    endpoint = (
        Endpoint.ARIZE
        if os.environ.get("ARIZE_REGION", "eu").lower() == "us"
        else Endpoint.ARIZE_EUROPE
    )
    provider = register(
        space_id=os.environ["ARIZE_SPACE_ID"],
        api_key=os.environ["ARIZE_API_KEY"],
        project_name=project_name,
        endpoint=endpoint,
        verbose=verbose,
    )
    OpenAIInstrumentor().instrument(tracer_provider=provider)
    return provider
