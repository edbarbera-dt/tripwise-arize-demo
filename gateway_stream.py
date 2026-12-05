"""Stream a completion from Vercel AI Gateway via the OpenAI SDK, traced to Arize AX.

Tracing: arize-otel registers an OTel tracer provider that exports to Arize AX;
OpenInference's OpenAIInstrumentor auto-captures every OpenAI SDK call as spans.

Env (from .env, never printed):
  VERCEL_AI_GATEWAY_API_KEY, ARIZE_SPACE_ID, ARIZE_API_KEY
"""

import os
import sys
from pathlib import Path

from arize.otel import Endpoint, register
from openai import OpenAI
from openinference.instrumentation.openai import OpenAIInstrumentor

MODEL = "nvidia/nemotron-3.5-lightning-free"
BASE_URL = "https://ai-gateway.vercel.sh/v1"
PROJECT_NAME = "arize-phoenix-1"
PROMPT = (
    "In 4 short sentences, explain what LLM tracing is and why an observability "
    "platform like Arize Phoenix is useful for it."
)


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def main() -> int:
    load_env(Path(__file__).parent / ".env")

    missing = [
        k
        for k in ("VERCEL_AI_GATEWAY_API_KEY", "ARIZE_SPACE_ID", "ARIZE_API_KEY")
        if not os.environ.get(k)
    ]
    if missing:
        print(f"Missing in .env: {', '.join(missing)}", file=sys.stderr)
        return 1

    tracer_provider = register(
        space_id=os.environ["ARIZE_SPACE_ID"],
        api_key=os.environ["ARIZE_API_KEY"],
        project_name=PROJECT_NAME,
        # Space lives in Arize's EU region; the default otlp.arize.com rejects it
        # with "invalid Space ID". Set ARIZE_REGION=us to use the default endpoint.
        endpoint=(
            Endpoint.ARIZE
            if os.environ.get("ARIZE_REGION", "eu").lower() == "us"
            else Endpoint.ARIZE_EUROPE
        ),
    )
    OpenAIInstrumentor().instrument(tracer_provider=tracer_provider)

    client = OpenAI(api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"], base_url=BASE_URL)

    stream = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT}],
        stream=True,
        stream_options={"include_usage": True},
    )

    served_model, usage = None, None
    for chunk in stream:
        served_model = chunk.model or served_model
        usage = chunk.usage or usage
        for choice in chunk.choices:
            text = choice.delta.content
            if text:
                print(text, end="", flush=True)

    print(f"\n\n[model={served_model} usage={usage.model_dump() if usage else None}]")

    # Flush buffered spans before exit (batch processor).
    tracer_provider.force_flush()
    tracer_provider.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
