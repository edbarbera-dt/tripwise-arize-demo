"""Keyless fallbacks for web_search / flight_search / hotel_search.

Used when TAVILY_API_KEY / SERPAPI_KEY are not set, or the paid APIs fail or run out of quota.
Two steps, in order:

1. DuckDuckGo HTML search (no API key): real web results, snippets only.
2. The planner's own LLM answering from its training knowledge, clearly flagged as unverified.

Every result says which step produced it, so the agents (and the traveller) know how far to trust it.
"""

import json
import re
from html import unescape
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from langchain_core.messages import HumanMessage, SystemMessage

from travel.config import get_llm
from travel.tracing import external_call, record_output

DDG_URL = "https://html.duckduckgo.com/html/"
TIMEOUT = 15
_UA = "Mozilla/5.0 (compatible; travel-planner-demo)"

_RESULT = re.compile(
    r'<a[^>]+class="result__a"[^>]+href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>'
    r'.*?<a[^>]+class="result__snippet"[^>]*>(?P<snippet>.*?)</a>',
    re.S,
)
_TAGS = re.compile(r"<[^>]+>")


def _clean(html: str) -> str:
    return re.sub(r"\s+", " ", unescape(_TAGS.sub("", html))).strip()


def _real_url(href: str) -> str:
    """DuckDuckGo wraps result links as //duckduckgo.com/l/?uddg=<encoded url>."""
    href = unescape(href)
    q = parse_qs(urlparse(href).query)
    return unquote(q["uddg"][0]) if "uddg" in q else href


def duckduckgo(query: str, max_results: int = 5) -> list[dict]:
    r = httpx.post(DDG_URL, data={"q": query}, headers={"User-Agent": _UA},
                   timeout=TIMEOUT, follow_redirects=True)
    r.raise_for_status()
    results = [
        {"title": _clean(m["title"]), "url": _real_url(m["href"]), "snippet": _clean(m["snippet"])[:600]}
        for m in _RESULT.finditer(r.text)
    ]
    # Drop sponsored results: their links go through duckduckgo.com/y.js.
    return [x for x in results if "duckduckgo.com/y.js" not in x["url"]][:max_results]


def llm_knowledge(query: str) -> str:
    """Last resort: answer from the model's own knowledge. Never invents live prices as fact."""
    reply = get_llm().invoke([
        SystemMessage(content=(
            "You are a travel research assistant with no internet access. Answer the query from "
            "general knowledge in under 150 words. Give typical ranges, not exact figures, for "
            "prices and schedules. If you do not know, say so. Never invent specific venue names, "
            "flight numbers or live availability."
        )),
        HumanMessage(content=query),
    ])
    return reply.content if isinstance(reply.content, str) else str(reply.content)


def search(query: str, reason: str, max_results: int = 5) -> str:
    """Run the fallback chain and return a JSON string shaped like Tavily's output."""
    base = {"fallback_reason": reason}
    ddg_error = None
    try:
        with external_call("DuckDuckGo", "search", {"query": query}, billable=False) as span:
            results = duckduckgo(query, max_results)
            out = {"source": "DuckDuckGo web search (keyless fallback)",
                   "note": "Snippets only, not live fares or rates: treat prices as indicative.",
                   "answer": None, "results": results, **base}
            record_output(span, json.dumps(out), result_count=len(results), fallback_reason=reason)
        if results:
            return json.dumps(out)
        ddg_error = "no results"
    except Exception as e:  # blocked, rate limited, offline, markup changed
        ddg_error = str(e)

    try:
        answer = llm_knowledge(query)
    except Exception as e:
        return json.dumps({"error": f"live search unavailable ({reason}); web fallback failed "
                                    f"({ddg_error}); model fallback failed ({e}).", **base})
    return json.dumps({
        "source": "model knowledge (no web access)",
        "note": f"UNVERIFIED: web fallback failed ({ddg_error}). Answer comes from the model's "
                "training data and may be out of date. Tell the traveller to check prices and "
                "opening hours themselves.",
        "answer": answer, "results": [], **base,
    })
