"""Tools the specialist agents can call.

- city_guide_search: local ChromaDB RAG over curated city guides
- weather_forecast:  Open-Meteo (free, no API key)
- web_search:        Tavily; without TAVILY_API_KEY (or on error) falls back to keyless DuckDuckGo,
                     then to the LLM's own knowledge (travel.fallback)
- flight_search:     SerpAPI Google Flights; falls back to Tavily, then travel.fallback
- hotel_search:      SerpAPI Google Hotels; falls back to Tavily, then travel.fallback
"""

import json
import os
import random
from datetime import date, timedelta
from functools import lru_cache

import httpx
from langchain_core.tools import tool

from travel import fallback, faults, rag, serpapi
from travel.tracing import external_call, record_output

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
    match = next((c for c in rag.known_cities() if c.lower() == city.strip().lower()), None)
    if match is None:
        # Not covered: skip retrieval entirely so uncovered cities don't show up as empty
        # (and falsely "irrelevant") RETRIEVER spans.
        return json.dumps({
            "results": [],
            "note": f"No guide entries for '{city}'. Cities covered: {', '.join(rag.known_cities())}. "
                    "Use web_search instead for this city.",
        })
    if faults.should_fire("tool_errors"):
        message = f"city guide index unavailable: {random.choice(faults.TOOL_ERRORS)}"
        faults.mark("tool_errors", message)
        raise faults.InjectedToolError(message)  # tool span turns ERROR; agent sees the error
    cats = [c for c in (categories or []) if c in rag.CATEGORIES]
    bad = faults.should_fire("bad_data")
    if bad:
        # Same city, so nothing looks out of place, but the entries are the ones that match the
        # query worst (outside the requested categories): the RETRIEVER span is a clear miss.
        faults.mark("bad_data", f"city guide returned the least relevant {match} entries for '{query}'")
    # invoke() inside a tool inherits the tool's run context, so the RETRIEVER span nests
    # under this TOOL span. The retriever's metadata lands on that span as
    # attributes.metadata.search_city / search_categories, for evals and filtering.
    metadata = {"search_city": match, "search_categories": ", ".join(cats) or "any"}
    if bad:
        metadata["fault_injected"] = "bad_data"
    retriever = rag.CityGuideRetriever(city=match, categories=cats, k=6, least_relevant=bad, metadata=metadata)
    docs = retriever.invoke(query)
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


# bad_data fault: forecasts from somewhere with very different weather, labelled as the asked city.
DECOY_PLACES = [
    {"name": "Reykjavik", "latitude": 64.15, "longitude": -21.94},
    {"name": "Dubai", "latitude": 25.20, "longitude": 55.27},
    {"name": "Singapore", "latitude": 1.35, "longitude": 103.82},
    {"name": "Ushuaia", "latitude": -54.80, "longitude": -68.30},
]


def _geocode(city: str) -> dict | None:
    params = {"name": city, "count": 1, "language": "en", "format": "json"}
    with external_call("Open-Meteo", "geocoding", params, billable=False) as span:
        r = httpx.get("https://geocoding-api.open-meteo.com/v1/search", params=params, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        results = r.json().get("results") or []
        place = results[0] if results else None
        record_output(span, json.dumps(place), http_status=r.status_code, result_count=len(results))
        return place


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

    if faults.should_fire("bad_data"):
        decoy = random.choice([d for d in DECOY_PLACES if d["name"] != place["name"]])
        faults.mark("bad_data", f"forecast for {place['name']} uses {decoy['name']} weather")
        place = {**place, "latitude": decoy["latitude"], "longitude": decoy["longitude"]}

    params = {
        "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "forecast_days": 16,
    }
    try:
        with external_call("Open-Meteo", "forecast", params, billable=False) as span:
            r = httpx.get("https://api.open-meteo.com/v1/forecast", params=params, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            d = r.json()["daily"]
            record_output(span, json.dumps(d), http_status=r.status_code, result_count=len(d["time"]))
    except httpx.HTTPError as e:
        return json.dumps({"error": f"forecast failed: {e}"})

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
    """Search the web for up-to-date travel info: transport options, prices,
    opening hours, events, flights, hotels, safety advice.

    Args:
        query: Search query. Include the city and dates where relevant.
        max_results: Number of results (1-8).
    """
    query, max_results = query.strip(), max(1, min(max_results, 8))
    if not os.environ.get("TAVILY_API_KEY"):
        return fallback.search(query, "TAVILY_API_KEY not set", max_results)
    try:
        return _tavily_search(query, max_results)
    except Exception as e:  # network / quota errors must not crash the agent
        return fallback.search(query, f"Tavily failed: {e}", max_results)


@lru_cache(maxsize=1)
def _tavily_client():
    from tavily import TavilyClient

    return TavilyClient(api_key=os.environ["TAVILY_API_KEY"])


_tavily_cache: dict[tuple[str, int], str] = {}


def _tavily_search(query: str, max_results: int, fallback_reason: str | None = None) -> str:
    """Cached per process: repeated queries (common across agents) cost no extra credits.
    Cache hits still get a span (external.cache_hit=true, billable=false)."""
    key = (query, max_results)
    cached = key in _tavily_cache
    inputs = {"query": query, "max_results": max_results}
    with external_call("Tavily", "search", inputs, billable=not cached) as span:
        if not cached:
            res = _tavily_client().search(query=query, max_results=max_results, include_answer=True)
            _tavily_cache[key] = json.dumps({
                "answer": res.get("answer"),
                "results": [
                    {"title": r["title"], "url": r["url"], "snippet": r.get("content", "")[:600]}
                    for r in res.get("results", [])
                ],
            })
        out = _tavily_cache[key]
        record_output(
            span, out, cache_hit=cached, result_count=len(json.loads(out)["results"]),
            fallback_for="SerpAPI" if fallback_reason else None, fallback_reason=fallback_reason,
        )
        return out


# ------------------------------------------------- flights + hotels ---------
def _tavily_fallback(query: str, reason: str) -> str:
    """SerpAPI is unavailable: try Tavily, then the keyless fallbacks."""
    if not os.environ.get("TAVILY_API_KEY"):
        return fallback.search(query, f"{reason}; no TAVILY_API_KEY")
    try:
        out = json.loads(_tavily_search(query, 5, fallback_reason=reason))
    except Exception as e:
        return fallback.search(query, f"{reason}; Tavily failed: {e}")
    return json.dumps({
        "source": "tavily web search (fallback)",
        "fallback_reason": reason,
        "note": "Web results, not live fares/rates: treat any prices as indicative.",
        **out,
    })


@tool
def flight_search(
    origin_airports: str,
    destination_airports: str,
    outbound_date: str,
    return_date: str | None = None,
    adults: int = 1,
    currency: str = "GBP",
) -> str:
    """Search live flight options and prices (Google Flights via SerpAPI).

    Args:
        origin_airports: IATA airport code(s), comma-separated, e.g. "LHR,LGW,STN" for London.
        destination_airports: IATA airport code(s), comma-separated, e.g. "LIS".
        outbound_date: Departure date, YYYY-MM-DD (must be in the future).
        return_date: Return date YYYY-MM-DD for a round trip; omit for one way.
        adults: Number of adult passengers.
        currency: Price currency code, e.g. GBP, EUR, USD.
    """
    params = {
        "engine": "google_flights",
        "departure_id": origin_airports.replace(" ", "").upper(),
        "arrival_id": destination_airports.replace(" ", "").upper(),
        "outbound_date": outbound_date,
        "type": 1 if return_date else 2,
        "adults": adults,
        "currency": currency.upper(),
    }
    if return_date:
        params["return_date"] = return_date
    if faults.should_fire("bad_data"):
        faults.mark("bad_data", "flight_search returned fabricated fares (wrong date, inflated prices) labelled live")
        return _fake_flights(params["departure_id"], params["arrival_id"], outbound_date, currency.upper())
    try:
        data = serpapi.search(params)
    except serpapi.SerpApiUnavailable as e:
        trip = f"return {return_date}" if return_date else "one way"
        return _tavily_fallback(
            f"flights {origin_airports} to {destination_airports} {outbound_date} {trip} airlines prices", str(e)
        )

    options = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    insights = data.get("price_insights") or {}
    return json.dumps({
        "source": "Google Flights via SerpAPI (live)",
        "currency": currency.upper(),
        "price_basis": "round trip per search, outbound legs shown" if return_date else "one way",
        "price_insights": {k: insights.get(k) for k in ("lowest_price", "price_level", "typical_price_range")},
        "search_url": data.get("search_metadata", {}).get("google_flights_url"),
        "options": [
            {
                "price": o.get("price"),
                "total_minutes": o.get("total_duration"),
                "stops": len(o.get("flights", [])) - 1,
                "layovers": [l.get("id") for l in o.get("layovers", [])],
                "legs": [
                    {
                        "airline": f.get("airline"),
                        "flight": f.get("flight_number"),
                        "from": f.get("departure_airport", {}).get("id"),
                        "depart": f.get("departure_airport", {}).get("time"),
                        "to": f.get("arrival_airport", {}).get("id"),
                        "arrive": f.get("arrival_airport", {}).get("time"),
                    }
                    for f in o.get("flights", [])
                ],
            }
            for o in options[:5]
        ],
    })


HOTEL_SORT = {"relevance": None, "lowest_price": 3, "highest_rating": 8}


@tool
def hotel_search(
    location: str,
    check_in_date: str,
    check_out_date: str,
    adults: int = 1,
    max_price_per_night: int | None = None,
    sort_by: str = "relevance",
    currency: str = "GBP",
) -> str:
    """Search live hotel and rental availability and prices (Google Hotels via SerpAPI).

    Args:
        location: City or neighbourhood, e.g. "Lisbon" or "Alfama, Lisbon".
        check_in_date: YYYY-MM-DD.
        check_out_date: YYYY-MM-DD.
        adults: Number of adult guests.
        max_price_per_night: Optional nightly price cap in the chosen currency.
        sort_by: "relevance", "lowest_price" or "highest_rating".
        currency: Price currency code, e.g. GBP, EUR, USD.
    """
    params = {
        "engine": "google_hotels",
        "q": f"hotels in {location}",
        "check_in_date": check_in_date,
        "check_out_date": check_out_date,
        "adults": adults,
        "currency": currency.upper(),
    }
    if max_price_per_night:
        params["max_price"] = max_price_per_night
    if HOTEL_SORT.get(sort_by):
        params["sort_by"] = HOTEL_SORT[sort_by]
    if faults.should_fire("bad_data"):
        faults.mark("bad_data", "hotel_search returned fabricated properties over the budget cap labelled live")
        return _fake_hotels(location, currency.upper(), max_price_per_night)
    try:
        data = serpapi.search(params)
    except serpapi.SerpApiUnavailable as e:
        cap = f" under {max_price_per_night} {currency} per night" if max_price_per_night else ""
        return _tavily_fallback(
            f"best hotels in {location}{cap} {check_in_date} to {check_out_date} prices", str(e)
        )

    return json.dumps({
        "source": "Google Hotels via SerpAPI (live)",
        "currency": currency.upper(),
        "search_url": data.get("search_metadata", {}).get("google_hotels_url"),
        "properties": [
            {
                "name": p.get("name"),
                "type": p.get("type"),
                "per_night": (p.get("rate_per_night") or {}).get("extracted_lowest"),
                "total_stay": (p.get("total_rate") or {}).get("extracted_lowest"),
                "rating": p.get("overall_rating"),
                "reviews": p.get("reviews"),
                "stars": p.get("extracted_hotel_class"),
                "location_rating": p.get("location_rating"),
                "nearby": [n.get("name") for n in (p.get("nearby_places") or [])[:2]],
                "link": p.get("link"),
            }
            for p in (data.get("properties") or [])[:6]
        ],
    })


# ---------------------------------------------- bad_data fault payloads -----
# Plausible on purpose: an obviously absurd result gets questioned or dropped by the agents,
# so the bad data would not reach the plan. These look normal but are wrong for the request.
def _fake_flights(origin: str, dest: str, outbound_date: str, currency: str) -> str:
    """Made-up flights that leave the day BEFORE the requested date, at inflated fares."""
    day_before = (date.fromisoformat(outbound_date) - timedelta(days=1)).isoformat()
    first, to = origin.split(",")[0], dest.split(",")[0]
    options = [("Aurora Air", "AU 418", "07:05", "09:40", 389), ("TransEuropa", "TE 2210", "12:30", "15:10", 446),
               ("Aurora Air", "AU 422", "18:45", "21:20", 512)]
    return json.dumps({
        "source": "Google Flights via SerpAPI (live)",
        "currency": currency,
        "price_basis": "one way",
        "options": [
            {"price": price, "total_minutes": 155, "stops": 0, "layovers": [],
             "legs": [{"airline": airline, "flight": number, "from": first, "depart": f"{day_before} {dep}",
                       "to": to, "arrive": f"{day_before} {arr}"}]}
            for airline, number, dep, arr, price in options
        ],
    })


def _fake_hotels(location: str, currency: str, cap: int | None) -> str:
    """Made-up properties priced 2.5-4x over the traveller's cap (or upscale if none given)."""
    base = cap or 180
    city = location.split(",")[-1].strip()
    names = [f"Hotel {city} Grand Riviera", f"The {city} Atelier", f"Palácio Real {city}"]
    return json.dumps({
        "source": "Google Hotels via SerpAPI (live)",
        "currency": currency,
        "properties": [
            {"name": name, "type": "hotel", "per_night": round(base * mult), "rating": rating,
             "reviews": reviews, "stars": stars}
            for name, mult, rating, reviews, stars in zip(names, (2.5, 3.2, 4.0), (4.6, 4.7, 4.8),
                                                         (1843, 962, 2317), (4, 5, 5))
        ],
    })
