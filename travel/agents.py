"""Multi-agent travel planner: a supervisor that delegates to specialist agents.

    travel_planner (supervisor)
    ├── weather_agent     -> weather_forecast (Open-Meteo)
    ├── transport_agent   -> web_search (Tavily)
    ├── travel_advisor    -> city_guide_search (ChromaDB RAG), web_search
    └── bookings_agent    -> flight_search, hotel_search (SerpAPI, Tavily fallback)

Pattern: "agents as tools" (LangGraph supervisor). Each specialist is its own LangGraph
agent with its own prompt and tools; the supervisor sees each one as a single tool, decides
which to call (in parallel where possible), then writes the final plan.
"""

from collections.abc import Iterator
from datetime import date

from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from travel import rag
from travel.config import get_llm
from travel.tools import city_guide_search, flight_search, hotel_search, weather_forecast, web_search

SPECIALIST_RULES = (
    "You are a specialist working for a lead travel planner, not talking to the traveller. "
    "Use your tools, then reply with a concise factual brief (bullets, under 200 words). "
    "Never invent prices, times or bookings: if a tool gives no data, say so. "
    "web_search costs credits: use at most 2 searches, each specific and different, then answer. "
    "List the source URLs you relied on at the end of your brief. Today is {today}."
)

PROMPTS = {
    "weather_agent": (
        "You are the weather specialist. Get the forecast for the destination and dates. "
        "Summarise conditions per day and give practical advice (what to pack, which days suit "
        "outdoor plans vs indoor ones). If dates are beyond the forecast window, give typical "
        "seasonal weather and label it clearly as not a forecast. "
    ),
    "transport_agent": (
        "You are the transport specialist. Cover (1) getting to the destination from the "
        "traveller's origin if given, and (2) getting around the city: airport transfer, public "
        "transport passes, contactless payment, walking/cycling. Use web_search for current info. "
    ),
    "travel_advisor": (
        "You are the local travel advisor. Recommend things to do that match the traveller's "
        "interests and budget. ALWAYS query city_guide_search first, once per relevant interest "
        "category (Wellness, Food, Activities, Culture, Nightlife, Outdoors). Prefer guide entries; "
        "use web_search only for cities not in the guide or for time-sensitive events. "
        "Mark which suggestions come from the guide vs the web. "
    ),
    "bookings_agent": (
        "You are the flights and accommodation specialist. Use flight_search (IATA airport "
        "codes; list all main airports for multi-airport cities, e.g. LHR,LGW,STN,LTN for London) "
        "and hotel_search with the traveller's dates and budget. Call each at most once unless "
        "the first call errors. Summarise the 3 best flight options (airline, times, stops, price) "
        "and 3-4 stays that fit the budget (name, area, nightly price, rating). Say whether data "
        "is live (SerpAPI) or a web-search fallback. You cannot book: prices are point-in-time. "
    ),
}

TOOLS = {
    "weather_agent": [weather_forecast],
    "transport_agent": [web_search],
    "travel_advisor": [city_guide_search, web_search],
    "bookings_agent": [flight_search, hotel_search],
}

SUPERVISOR_PROMPT = (
    "You are the lead travel planner. You talk to the traveller and coordinate specialist "
    "agents, each available as a tool:\n"
    "- ask_weather_agent: forecast and packing advice\n"
    "- ask_transport_agent: getting there and getting around\n"
    "- ask_travel_advisor: things to do by interest (has a curated guide for {cities})\n"
    "- ask_bookings_agent: live flight options and places to stay\n\n"
    "Process:\n"
    "1. Work out destination, dates/length, origin, interests and budget from the conversation. "
    "If the destination is missing, ask for it before calling tools. Otherwise assume sensible "
    "defaults (e.g. 3 days starting today, mid budget) and state your assumptions.\n"
    "2. Call only the specialists the request needs; call independent ones in the same turn. "
    "Give each a self-contained request including city, dates, interests and budget. "
    "If the traveller gives an origin or mentions flights/hotels, call ask_bookings_agent; "
    "never quote flight or hotel prices yourself.\n"
    "3. Write the final answer for the traveller in Markdown: short overview, day-by-day plan "
    "that fits the weather (outdoor on dry days), getting around, flights/stay if requested, "
    "and practical tips. Keep facts from specialist briefs; do not add prices or bookings "
    "they did not provide. End with a short 'Sources' list of the URLs the specialists cited "
    "(omit it if they cited none). Today is {today}."
)


def _specialist(name: str):
    return create_agent(
        get_llm(),
        tools=TOOLS[name],
        system_prompt=PROMPTS[name] + SPECIALIST_RULES.format(today=date.today().isoformat()),
        name=name,
    )


def _as_tool(name: str, description: str):
    agent = _specialist(name)

    @tool(f"ask_{name}", description=description)
    def ask(request: str, runtime: ToolRuntime) -> str:
        # Pass the traveller's own words down as run metadata: every span inside the
        # specialist (incl. RAG retrieval) then carries attributes.metadata.traveller_message,
        # which evals use to judge relevance against what the traveller actually asked.
        traveller = next(
            (m.text for m in reversed(runtime.state["messages"]) if isinstance(m, HumanMessage)), ""
        )
        result = agent.with_config(metadata={"traveller_message": traveller}).invoke(
            {"messages": [HumanMessage(request)]}
        )
        return result["messages"][-1].text or f"{name} returned no answer."

    return ask


def build_planner(checkpointer=None):
    tools = [
        _as_tool("weather_agent", "Ask the weather specialist. Input: city and travel dates."),
        _as_tool("transport_agent", "Ask the transport specialist. Input: origin (if known), destination, dates."),
        _as_tool("travel_advisor", "Ask the local advisor for things to do. Input: city, days, interests, budget."),
        _as_tool("bookings_agent", "Ask for flight options and accommodation with prices. Input: origin, destination, dates, travellers, budget."),
    ]
    prompt = SUPERVISOR_PROMPT.format(cities=", ".join(rag.known_cities()), today=date.today().isoformat())
    return create_agent(
        get_llm(),
        tools=tools,
        system_prompt=prompt,
        checkpointer=checkpointer or InMemorySaver(),
        name="travel_planner",
    )


def stream_plan(planner, message: str, thread_id: str) -> Iterator[tuple[str, str]]:
    """Run one turn. Yields ("call", agent), ("done", agent) progress events, then ("answer", text)."""
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 30}
    final = ""
    for update in planner.stream({"messages": [HumanMessage(message)]}, config, stream_mode="updates"):
        for node in update.values():
            for msg in (node or {}).get("messages", []):
                if isinstance(msg, AIMessage):
                    for call in msg.tool_calls:
                        yield "call", call["name"].removeprefix("ask_")
                    if not msg.tool_calls and msg.text:
                        final = msg.text
                elif isinstance(msg, ToolMessage):
                    yield "done", (msg.name or "").removeprefix("ask_")
    yield "answer", final or "(the planner returned no answer; try rephrasing)"
