# Travel planner (multi-agent, LangGraph + local RAG)

A travel-planning assistant built as a supervisor agent that delegates to specialist agents,
traced end to end in Arize AX.

```
travel_planner (supervisor, LangGraph)
├── weather_agent     -> weather_forecast   (Open-Meteo, free, no key)
├── transport_agent   -> web_search         (Tavily)
├── travel_advisor    -> city_guide_search  (ChromaDB local RAG) + web_search
└── bookings_agent    -> flight_search, hotel_search (SerpAPI, Tavily fallback)
```

- **Orchestration:** LangGraph via `langchain.agents.create_agent`, "agents as tools" supervisor
  pattern. Conversation memory per thread (`InMemorySaver`).
- **RAG:** ChromaDB persisted in `.chroma/`, embeddings from Chroma's built-in ONNX
  all-MiniLM-L6-v2 (local, no API). Source data: `travel/data/city_guides.json`:
  6 cities (London, Paris, Barcelona, Lisbon, Tokyo, New York) x 6 interest categories
  (Wellness, Food, Activities, Culture, Nightlife, Outdoors). Cities not in the guide fall back to web search.
- **LLM:** Azure AI Foundry deployment (OpenAI-compatible v1 endpoint), chosen with
  `LLM_PROVIDER=azure`. `LLM_PROVIDER=vercel` falls back to `nvidia/nemotron-3.5-lightning-free`
  via Vercel AI Gateway. Both live in `travel/config.py:get_llm`.
- **Flights + hotels:** SerpAPI Google Flights / Google Hotels (live prices). Before the first
  search the free Account API is checked; when the monthly quota is used up (or SerpAPI errors)
  both tools fall back to Tavily web search and say so.
- **Web search:** Tavily (`tavily-python` SDK), only where live data matters: transport,
  the advisor for cities outside the guide or dated events, and the SerpAPI fallback. Each specialist is
  capped at 2 searches and identical queries are cached per process (~4-5 searches per plan).
- **Tracing:** Arize AX (EU endpoint) through `openinference-instrumentation-langchain`.
  Optional: the app runs untraced if the Arize keys are missing.
  Every third-party API call (Tavily, SerpAPI, Open-Meteo) gets its own child span under the
  calling tool, named e.g. `SerpAPI google_flights`, with tag `external-api` and attributes
  `external.service`, `external.operation`, `external.billable`, `external.cache_hit`,
  `external.result_count`, `external.fallback_for` / `external.fallback_reason`,
  `external.quota_exhausted`. Filter in Arize on `attributes.external.service` or the tag.
  Every span inside a specialist carries `metadata.traveller_message` (the traveller's own words).
  RAG `RETRIEVER` spans also carry `metadata.search_city` / `metadata.search_categories`; cities
  outside the guide skip retrieval, so every RETRIEVER span is a real search.
- **Evals (Arize AX):** `City Guide RAG Relevance` LLM-as-judge on RETRIEVER spans (continuous):
  `relevant` if at least one retrieved entry delivers the query's specific topic without clashing
  with the traveller's constraints.

## Setup

```bash
uv pip install --python .venv/bin/python -r requirements.txt
```

```bash
cp .env.example .env
```

Fill in the `AZURE_AI_FOUNDRY_*` values (the Foundry project endpoint is fine; it is mapped to
`<host>/openai/v1`), `TAVILY_API_KEY` (web search), `SERPAPI_KEY` (flights/hotels), and optionally the Arize keys.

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

A full plan takes about 10 s on Azure (DeepSeek-V4.1-Flash), or several minutes on the free nemotron fallback.

## Layout

| Path | What |
|------|------|
| `travel/config.py` | env loading, `get_llm()` model factory (Azure AI Foundry or Vercel) |
| `travel/rag.py` | ChromaDB index build + filtered semantic search |
| `travel/tools.py` | `city_guide_search`, `weather_forecast`, `web_search`, `flight_search`, `hotel_search` tools |
| `travel/serpapi.py` | SerpAPI client with quota check and fallback signal |
| `travel/agents.py` | specialist agents, supervisor, `stream_plan()` |
| `travel/tracing.py` | Arize AX tracing setup |
| `plan.py` / `app.py` | CLI / Streamlit UI |

## Known limits

- Without `TAVILY_API_KEY`, transport answers (and bookings once SerpAPI is unavailable) come from model knowledge and
  may contain made-up prices or venue names.
- Flight and hotel prices are live but point-in-time; nothing is booked. In Tavily fallback they are indicative only.
