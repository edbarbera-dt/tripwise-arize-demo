"""Env loading and the shared chat-model factory.

Every agent gets its model from get_llm(), so swapping provider is a one-place change.
Today: Vercel AI Gateway (OpenAI-compatible). Next: Azure AI Foundry (see the commented
block in get_llm and the matching vars in .env.example).
"""

import os
from functools import lru_cache
from pathlib import Path

from langchain_openai import ChatOpenAI

ROOT = Path(__file__).resolve().parent.parent
PROJECT_NAME = "travel-planner"

# --- Current provider: Vercel AI Gateway --------------------------------------
MODEL = "nvidia/nemotron-3.5-lightning-free"
GATEWAY_BASE_URL = "https://ai-gateway.vercel.sh/v1"

# --- Next provider: Azure AI Foundry (not active yet) -------------------------
# Foundry exposes an OpenAI-compatible v1 endpoint, so ChatOpenAI works unchanged:
#   AZURE_AI_FOUNDRY_ENDPOINT    = https://<resource>.services.ai.azure.com/openai/v1
#   AZURE_AI_FOUNDRY_API_KEY     = <key from the Foundry portal>
#   AZURE_AI_FOUNDRY_DEPLOYMENT  = <your model deployment name, e.g. gpt-4.1-mini>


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


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    load_env()

    # --- Azure AI Foundry: uncomment this block (and comment out the Vercel block) ---
    # require_env("AZURE_AI_FOUNDRY_ENDPOINT", "AZURE_AI_FOUNDRY_API_KEY", "AZURE_AI_FOUNDRY_DEPLOYMENT")
    # return ChatOpenAI(
    #     model=os.environ["AZURE_AI_FOUNDRY_DEPLOYMENT"],
    #     base_url=os.environ["AZURE_AI_FOUNDRY_ENDPOINT"],
    #     api_key=os.environ["AZURE_AI_FOUNDRY_API_KEY"],
    #     max_tokens=4000,
    #     timeout=180,
    #     max_retries=3,
    # )

    # --- Vercel AI Gateway (current) ---
    require_env("VERCEL_AI_GATEWAY_API_KEY")
    return ChatOpenAI(
        model=MODEL,
        base_url=GATEWAY_BASE_URL,
        api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"],
        # nemotron spends many tokens on reasoning before answering; leave headroom.
        max_tokens=4000,
        timeout=180,
        max_retries=3,
    )
