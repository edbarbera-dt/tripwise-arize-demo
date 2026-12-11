"""Multi-agent travel planner: a supervisor that delegates to specialist agents.

    travelwise_planner (supervisor)
    ├── weather_agent     -> weather_forecast (Open-Meteo)
    ├── transport_agent   -> web_search (Tavily, keyless fallback)
    ├── travel_advisor    -> city_guide_search (ChromaDB RAG), web_search
    └── bookings_agent    -> flight_search, hotel_search (SerpAPI, then Tavily, then keyless fallback)

Pattern: "agents as tools" (LangGraph supervisor). Each specialist is its own LangGraph
agent with its own prompt and tools; the supervisor sees each one as a single tool, decides
which to call (in parallel where possible), then writes the final plan.
Supervisor prompt versions live in arize_config/prompts/supervisor.py (synced to Arize).
"""

import json
from collections.abc import Iterator
from datetime import date

from langchain.agents import create_agent
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

from arize_config.prompts.supervisor import DEFAULT_PROMPT_VERSION, SUPERVISOR_PROMPTS
from travel import faults, rag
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


def _specialist(name: str):
    return create_agent(
        get_llm(),
        tools=TOOLS[name],
        system_prompt=PROMPTS[name] + SPECIALIST_RULES.format(today=date.today().isoformat()),
        middleware=faults.MIDDLEWARE,  # inert unless fault injection is on for the turn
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


def build_planner(checkpointer=None, prompt_version: str = DEFAULT_PROMPT_VERSION):
    tools = [
        _as_tool("weather_agent", "Ask the weather specialist. Input: city and travel dates."),
        _as_tool("transport_agent", "Ask the transport specialist. Input: origin (if known), destination, dates."),
        _as_tool("travel_advisor", "Ask the local advisor for things to do. Input: city, days, interests, budget."),
        _as_tool("bookings_agent", "Ask for flight options and accommodation with prices. Input: origin, destination, dates, travellers, budget."),
    ]
    prompt = SUPERVISOR_PROMPTS[prompt_version].format(
        cities=", ".join(rag.known_cities()), today=date.today().isoformat()
    )
    planner = create_agent(
        get_llm(),
        tools=tools,
        system_prompt=prompt,
        checkpointer=checkpointer or InMemorySaver(),
        middleware=faults.MIDDLEWARE,
        name="travelwise_planner",
    )
    planner.prompt_version = prompt_version  # read by stream_plan for span metadata
    return planner


def _thread_briefs(planner, config) -> str:
    """Every specialist brief in the thread so far (follow-up turns may reuse earlier ones)."""
    messages = planner.get_state(config).values.get("messages", [])
    return "\n\n".join(
        f"### {m.name.removeprefix('ask_')}\n{m.text}"
        for m in messages
        if isinstance(m, ToolMessage) and (m.name or "").startswith("ask_")
    )


def stream_plan(
    planner, message: str, thread_id: str, record: dict | None = None, on_call=None,
    fault_config: faults.FaultConfig | None = None,
) -> Iterator[tuple[str, str]]:
    """Run one turn. Yields ("call", agent), ("done", agent) progress events, then ("answer", text).

    The turn runs inside a `travelwise_plan` CHAIN span (parent of the LangGraph spans) with:
      input.value / output.value       traveller message / final plan
      metadata.specialist_briefs       the briefs the plan should be grounded in
      metadata.agents_called           specialists called this turn
      metadata.prompt_version          supervisor prompt version
      metadata.faults_enabled / faults_fired / fault_details / fault_rate   (travel.faults)
    The Plan Groundedness eval in Arize AX reads these. If `record` is given it is filled
    with plan, briefs and agents_called (used by arize_config/experiments).
    """
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 30}
    version = getattr(planner, "prompt_version", DEFAULT_PROMPT_VERSION)
    tracer = trace.get_tracer("travelwise")
    with tracer.start_as_current_span(
        "travelwise_plan",
        attributes={
            "openinference.span.kind": "CHAIN",
            "input.value": message,
            "input.mime_type": "text/plain",
            "session.id": thread_id,
        },
    ) as span, faults.turn_scope(fault_config or faults.FaultConfig.from_env()) as turn:
        if turn.hallucination:
            faults.mark("hallucination", f"hallucination mode: {turn.hallucination}", span)
        final = ""
        called: list[str] = []
        meta = {"prompt_version": version}
        try:
            for update in planner.stream({"messages": [HumanMessage(message)]}, config, stream_mode="updates"):
                for node in update.values():
                    for msg in (node or {}).get("messages", []):
                        if isinstance(msg, AIMessage):
                            for call in msg.tool_calls:
                                agent = call["name"].removeprefix("ask_")
                                called.append(agent)
                                if on_call is not None:
                                    on_call(agent, str((call.get("args") or {}).get("request", "")))
                                yield "call", agent
                            if not msg.tool_calls and msg.text:
                                final = msg.text
                        elif isinstance(msg, ToolMessage):
                            yield "done", (msg.name or "").removeprefix("ask_")
            answer = final or "(the planner returned no answer; try rephrasing)"
            briefs = _thread_briefs(planner, config)
            agents = sorted(set(called))
            span.set_attribute("output.value", answer)
            span.set_attribute("output.mime_type", "text/plain")
            meta.update(specialist_briefs=briefs or "(no specialist was called)",
                        agents_called=", ".join(agents) or "none")
            if record is not None:
                record.update(plan=answer, briefs=briefs, agents_called=agents, prompt_version=version)
            span.set_status(Status(StatusCode.OK))
        finally:
            # Also on failure (e.g. an injected LLM error): the span is then marked ERROR by the
            # tracer, and still says which faults were on and which fired.
            meta.setdefault("agents_called", ", ".join(sorted(set(called))) or "none")
            meta.update(faults.summary(turn))
            span.set_attribute("metadata", json.dumps(meta))
            if turn.fired:
                span.set_attribute("tag.tags", [faults.FAULT_TAG])
    yield "answer", answer
