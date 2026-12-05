"""Tools the specialist agents can call.

- city_guide_search: local ChromaDB RAG over curated city guides
- weather_forecast:  Open-Meteo (free, no API key)
- web_search:        Tavily (needs TAVILY_API_KEY; degrades gracefully without it)
"""

import json
import os
from datetime import date

import httpx
from langchain_core.tools import tool

from travel import rag

HTTP_TIMEOUT = 20


# ---------------------------------------------------------------- RAG -------
@tool
def city_guide_search(city: str, query: str, categories: list[str] | None = None) -> str:
    """Search the curated city guide database for things to do.

    Args:
        city: City name, e.g. "Lisbon".
        query: What the traveller wants, e.g. "relaxing spa afternoon" or "cheap local dinner".
        categories: Optional interest filter, any of: Wellness, Food, Activities, Culture,
            Nightlife, Outdoors.
    """
    # invoke() inside a tool inherits the tool's run context, so the RETRIEVER span nests
    # under this TOOL span in the trace.
    docs = rag.CityGuideRetriever(city=city, categories=categories, k=6).invoke(query)
    if not docs:
        return json.dumps({
            "results": [],
            "note": f"No guide entries for '{city}'. Cities covered: {', '.join(rag.known_cities())}. "
                    "Use web_search instead for this city.",
        })
    return json.dumps({"results": [
        {"name": m["name"], "category": m["category"], "area": m["area"], "budget": m["budget"],
         "details": d.page_content, "relevance": m["score"]}
        for d in docs
        for m in [d.metadata]
    ]})


# ------------------------------------------------------------ weather -------
WMO_CODES = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers",
    81: "rain showers", 82: "violent rain showers", 95: "thunderstorm", 96: "thunderstorm with hail",
    99: "thunderstorm with hail",
}


def _geocode(city: str) -> dict | None:
    r = httpx.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": city, "count": 1, "language": "en", "format": "json"},
        timeout=HTTP_TIMEOUT,
    )
    r.raise_for_status()
    results = r.json().get("results") or []
    return results[0] if results else None


@tool
def weather_forecast(city: str, start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily weather forecast for a city (up to 16 days ahead).

    Args:
        city: City name.
        start_date: Optional ISO date (YYYY-MM-DD). Defaults to today.
        end_date: Optional ISO date (YYYY-MM-DD). Defaults to 7 days from start.
    """
    try:
        place = _geocode(city)
    except httpx.HTTPError as e:
        return json.dumps({"error": f"geocoding failed: {e}"})
    if not place:
        return json.dumps({"error": f"unknown city '{city}'"})

    params = {
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 16,
    }
    try:
        r = httpx.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
    except httpx.HTTPError as e:
        return json.dumps({"error": f"forecast failed: {e}"})
    d = r.json()["daily"]

    days = [
        {"date": day, "summary": WMO_CODES.get(code, f"code {code}"), "max_c": hi, "min_c": lo, "rain_chance_pct": rain}
        for day, code, hi, lo, rain in zip(
            d["time"], d["weather_code"], d["temperature_2m_max"], d["temperature_2m_min"],
            d["precipitation_probability_max"],
        )
    ]
    start = start_date or date.today().isoformat()
    in_range = [x for x in days if x["date"] >= start and (end_date is None or x["date"] <= end_date)]
    if not end_date:
        in_range = in_range[:7]
    out = {"city": place["name"], "country": place.get("country"), "days": in_range}
    if not in_range:
        out["note"] = (f"Dates are beyond the 16-day forecast window (last day {days[-1]['date']}). "
                       "Give typical seasonal weather instead and say it is not a forecast.")
    return json.dumps(out)


# --------------------------------------------------------- web search -------
@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Search the web (Tavily) for up-to-date travel info: transport options, prices,
    opening hours, events, flights, hotels, safety advice.

    Args:
        query: Search query. Include the city and dates where relevant.
        max_results: Number of results (1-8).
    """
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return json.dumps({"error": "web search unavailable (TAVILY_API_KEY not set). "
                                    "Answer from general knowledge and say it is unverified."})
    from tavily import TavilyClient

    try:
        res = TavilyClient(api_key=key).search(
            query=query, max_results=max(1, min(max_results, 8)), include_answer=True,
        )
    except Exception as e:  # network / quota errors should not crash the agent
        return json.dumps({"error": f"web search failed: {e}"})
    return json.dumps({
        "answer": res.get("answer"),
        "results": [
            {"title": r["title"], "url": r["url"], "snippet": r.get("content", "")[:600]}
            for r in res.get("results", [])
        ],
    })
