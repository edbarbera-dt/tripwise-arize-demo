# Travel planner (multi-agent, LangGraph + local RAG)

A travel-planning assistant built as a supervisor agent that delegates to specialist agents,
traced end to end in Arize AX.

```
travel_planner (supervisor, LangGraph)
├── weather_agent     -> weather_forecast   (Open-Meteo, free, no key)
├── transport_agent   -> web_search         (Tavily)
├── travel_advisor    -> city_guide_search  (ChromaDB local RAG) + web_search
└── bookings_agent    -> web_search         (indicative flights + accommodation)
```

- **Orchestration:** LangGraph via `langchain.agents.create_agent`, "agents as tools" supervisor
  pattern. Conversation memory per thread (`InMemorySaver`).
- **RAG:** ChromaDB persisted in `.chroma/`, embeddings from Chroma's built-in ONNX
  all-MiniLM-L6-v2 (local, no API). Source data: `travel/data/city_guides.json`:
  6 cities (London, Paris, Barcelona, Lisbon, Tokyo, New York) x 6 interest categories
  (Wellness, Food, Activities, Culture, Nightlife, Outdoors). Cities not in the guide fall back to web search.
- **LLM:** `nvidia/nemotron-3.5-lightning-free` via Vercel AI Gateway. Azure AI Foundry is
  stubbed (commented out) in `travel/config.py:get_llm`.
- **Tracing:** Arize AX (EU endpoint) through `openinference-instrumentation-langchain`.
  Optional: the app runs untraced if the Arize keys are missing.

## Setup

```bash
uv pip install --python .venv/bin/python -r requirements.txt
```

```bash
cp .env.example .env
```

Fill in `VERCEL_AI_GATEWAY_API_KEY`, `TAVILY_API_KEY` (web search), and optionally the Arize keys.

```bash
.venv/bin/python -m travel.rag
```

builds the RAG index (also built automatically on first run). Edit `city_guides.json` and re-run to update it.

## Run

```bash
.venv/bin/python plan.py "3 days in Lisbon next week, into food and wellness, mid budget, flying from London"
```

```bash
.venv/bin/python plan.py
```

(interactive chat), or the web UI:

```bash
.venv/bin/streamlit run app.py
```

The free nemotron model reasons heavily: expect a few minutes per full plan.

## Layout

| Path | What |
|------|------|
| `travel/config.py` | env loading, `get_llm()` model factory (Vercel now, Azure AI Foundry stub) |
| `travel/rag.py` | ChromaDB index build + filtered semantic search |
| `travel/tools.py` | `city_guide_search`, `weather_forecast`, `web_search` tools |
| `travel/agents.py` | specialist agents, supervisor, `stream_plan()` |
| `travel/tracing.py` | Arize AX tracing setup |
| `plan.py` / `app.py` | CLI / Streamlit UI |

## Known limits

- Without `TAVILY_API_KEY`, transport and bookings answers come from model knowledge and
  may contain made-up prices or venue names.
- Flights and accommodation are search-based and indicative only: no live prices or booking.
