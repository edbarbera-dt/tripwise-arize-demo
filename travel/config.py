"""Env loading and the shared chat-model factory.

Every agent gets its model from get_llm(), so swapping provider is a one-place change.
Pick the provider with LLM_PROVIDER in .env:
  azure   Azure AI Foundry deployment (OpenAI-compatible v1 endpoint)
  vercel  Vercel AI Gateway, nvidia/nemotron-3.5-lightning-free (previous default)
"""

import os
import re
from functools import lru_cache
from pathlib import Path

from langchain_openai import ChatOpenAI

ROOT = Path(__file__).resolve().parent.parent
PROJECT_NAME = "travel-planner"

# --- Vercel AI Gateway ---------------------------------------------------------
VERCEL_MODEL = "nvidia/nemotron-3.5-lightning-free"
GATEWAY_BASE_URL = "https://ai-gateway.vercel.sh/v1"

# --- Azure AI Foundry ----------------------------------------------------------
#   AZURE_AI_FOUNDRY_ENDPOINT    project endpoint (https://<resource>.services.ai.azure.com/api/projects/<project>)
#                                or the OpenAI v1 endpoint (https://<resource>.services.ai.azure.com/openai/v1)
#   AZURE_AI_FOUNDRY_API_KEY     key from the Foundry portal
#   AZURE_AI_FOUNDRY_DEPLOYMENT  model deployment name, e.g. gpt-4.1-mini


def azure_base_url(endpoint: str) -> str:
    """Map any Foundry/Azure OpenAI endpoint form to its OpenAI-compatible v1 base URL.

    A project endpoint (.../api/projects/<name>) is for the Foundry Agents/projects SDK;
    chat completions for the resource live at <resource host>/openai/v1.
    """
    m = re.match(r"(https://[^/]+)", endpoint.strip())
    if not m:
        raise SystemExit("AZURE_AI_FOUNDRY_ENDPOINT is not an https URL")
    return f"{m.group(1)}/openai/v1"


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


def provider() -> str:
    load_env()
    if os.environ.get("MODEL_OVERRIDE", "").strip():
        return _split_override()[0]
    return base_provider()


def base_provider() -> str:
    load_env()
    return os.environ.get("LLM_PROVIDER", "vercel").strip().lower()


def _split_override() -> tuple[str, str]:
    """MODEL_OVERRIDE is "<provider>:<model>", e.g. azure:gpt-4.1 or vercel:openai/gpt-4o-mini."""
    prov, sep, model = os.environ["MODEL_OVERRIDE"].strip().partition(":")
    if not sep or prov not in ("azure", "vercel") or not model:
        raise SystemExit("MODEL_OVERRIDE must look like azure:<deployment> or vercel:<gateway model id>")
    return prov, model


def model_name() -> str:
    """The model the agents run on (MODEL_OVERRIDE wins over .env)."""
    load_env()
    if os.environ.get("MODEL_OVERRIDE", "").strip():
        return _split_override()[1]
    return _default_model(base_provider())


def _default_model(prov: str) -> str:
    return os.environ.get("AZURE_AI_FOUNDRY_DEPLOYMENT", "") if prov == "azure" else VERCEL_MODEL


@lru_cache(maxsize=None)
def _build(prov: str, model: str) -> ChatOpenAI:
    if prov == "azure":
        require_env("AZURE_AI_FOUNDRY_ENDPOINT", "AZURE_AI_FOUNDRY_API_KEY")
        return ChatOpenAI(
            model=model,
            base_url=azure_base_url(os.environ["AZURE_AI_FOUNDRY_ENDPOINT"]),
            api_key=os.environ["AZURE_AI_FOUNDRY_API_KEY"],
            max_tokens=4000,
            timeout=120,
            max_retries=3,
        )

    require_env("VERCEL_AI_GATEWAY_API_KEY")
    return ChatOpenAI(
        model=model,
        base_url=GATEWAY_BASE_URL,
        api_key=os.environ["VERCEL_AI_GATEWAY_API_KEY"],
        # reasoning models spend many tokens thinking before answering; leave headroom.
        max_tokens=4000,
        timeout=180,
        max_retries=3,
    )


def get_llm() -> ChatOpenAI:
    """Chat model for the agents. Honours MODEL_OVERRIDE (used by arize_config/experiments/models.py)."""
    if provider() == "azure" and not model_name():
        require_env("AZURE_AI_FOUNDRY_DEPLOYMENT")
    return _build(provider(), model_name())


def get_judge_llm() -> ChatOpenAI:
    """Model for LLM judges. Ignores MODEL_OVERRIDE so every compared model is scored by the same judge."""
    prov = base_provider()
    return _build(prov, _default_model(prov))
