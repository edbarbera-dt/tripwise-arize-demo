"""SerpAPI (Google Flights / Google Hotels) with quota awareness.

The free plan has a monthly search quota. Before the first search in a process we ask
SerpAPI's Account API (free, does not use quota) how many searches are left; a 429 or a
"run out of searches" error mid-run also marks the quota as exhausted. Once exhausted,
callers (travel.tools) fall back to Tavily for the rest of the process.
"""

import json
import os

import httpx

from travel.tracing import external_call, record_output

SEARCH_URL = "https://serpapi.com/search.json"
ACCOUNT_URL = "https://serpapi.com/account.json"
TIMEOUT = 60


class SerpApiUnavailable(Exception):
    """SerpAPI cannot serve this request; the caller should fall back."""


_exhausted_reason: str | None = None
_quota_checked = False


def _key() -> str:
    key = os.environ.get("SERPAPI_KEY")
    if not key:
        raise SerpApiUnavailable("SERPAPI_KEY not set")
    return key


def _check_quota() -> None:
    global _quota_checked, _exhausted_reason
    if _quota_checked:
        return
    _quota_checked = True
    try:
        with external_call("SerpAPI", "account", {}, billable=False) as span:
            r = httpx.get(ACCOUNT_URL, params={"api_key": _key()}, timeout=20)
            r.raise_for_status()
            left = r.json().get("total_searches_left", 1)
            record_output(span, json.dumps({"total_searches_left": left}), http_status=r.status_code,
                          searches_left=left)
        if left <= 0:
            _exhausted_reason = "monthly SerpAPI search quota used up"
    except httpx.HTTPError:
        pass  # can't tell; try the search and let it fail if it must


def search(params: dict) -> dict:
    """Run one SerpAPI search. Raises SerpApiUnavailable when we should fall back."""
    key = _key()
    _check_quota()
    if _exhausted_reason:
        raise SerpApiUnavailable(_exhausted_reason)
    query = {**params, "hl": "en", "gl": "uk"}
    try:
        return _search(params, query, key)
    except httpx.HTTPError as e:  # incl. injected faults raised as the span opens
        raise SerpApiUnavailable(f"SerpAPI request failed: {e}") from e


def _search(params: dict, query: dict, key: str) -> dict:
    global _exhausted_reason
    with external_call("SerpAPI", params.get("engine", "search"), query, billable=True) as span:
        try:
            r = httpx.get(SEARCH_URL, params={**query, "api_key": key}, timeout=TIMEOUT)
        except httpx.HTTPError as e:
            raise SerpApiUnavailable(f"SerpAPI request failed: {e}") from e
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        error = data.get("error") or (None if r.is_success else f"HTTP {r.status_code}")
        if r.status_code == 429 or (error and "run out of searches" in error.lower()):
            _exhausted_reason = "monthly SerpAPI search quota used up"
            span.set_attribute("external.quota_exhausted", True)
            raise SerpApiUnavailable(_exhausted_reason)
        if error:
            raise SerpApiUnavailable(f"SerpAPI error: {error}")
        results = data.get("properties") or (data.get("best_flights") or []) + (data.get("other_flights") or [])
        record_output(
            span, json.dumps({"search_metadata": data.get("search_metadata"), "result_count": len(results)}),
            http_status=r.status_code, result_count=len(results),
            serpapi_search_id=(data.get("search_metadata") or {}).get("id"),
        )
        return data
