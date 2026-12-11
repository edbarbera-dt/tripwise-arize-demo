# Tripwise: how it works

Technical reference. For setup, see [README.md](README.md).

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
  Each turn runs inside a `travel_plan` CHAIN span (root of the trace): input = traveller message,
  output = final plan, `metadata.specialist_briefs` (all briefs in the thread), `metadata.agents_called`,
  `metadata.prompt_version`, and `session.id` = chat thread.
- **Evals (Arize AX, continuous, judge = DeepSeek-V4.1-Flash via the `Azure-LLM-as-a-Judge` integration):**
  - `City Guide RAG Relevance` on RETRIEVER spans: `relevant` if at least one retrieved entry delivers
    the query's specific topic without clashing with the traveller's constraints.
  - `Plan Groundedness` on `travel_plan` spans (filter `name = 'travel_plan'`): `grounded` if every venue,
    price, flight, hotel, time and weather figure in the final plan appears in a specialist brief.
    Catches the supervisor inventing details, e.g. when Tavily/SerpAPI are unavailable. Template lives in
    `travel/evals.py` (`.venv/bin/python -m travel.evals` prints it).
- **Experiments (Arize AX):** `experiments.py` runs the planner once per supervisor prompt version
  (`SUPERVISOR_PROMPTS` in `travel/agents.py`) on an Arize dataset. Tavily and SerpAPI are off during
  experiments (monthly quota), so runs also test whether the planner admits missing data.
  - Prompts: v1 original; v2 explicit routing + grounding; v3 v2 + 250-word fixed layout; v4 v2 + request
    triage (out of scope, injection, impossible asks, multi-city) + a "Data gaps" section.
  - Datasets (source in `travel/data/`, uploaded with `ax datasets create`): `travel-planner-requests` (15,
    core scenarios), `travel-planner-edge-cases` (14, with `expected_behavior`), `travel-planner-constraints`
    (10, with `constraints` + `expected_behavior`), `travel-planner-from-traces` (17, real requests from traces).
  - `Plan Decision Check` (Decision Judge, `Decision-1.1`): **disabled, not part of the project's evals for now.**
    Definition kept in `travel/decision_eval.py` (nothing imports it). Arize rejects Foundry's `Decision-1.1` on the
    OPEN_AI and AZURE_OPEN_AI integrations, and a LiteLLM proxy workaround did not forward the call. Retry when Arize
    supports Foundry-hosted Decision models.
  - Evaluators: `plan_groundedness` (LLM judge), `correct_routing` (code), `constraint_adherence` (LLM judge
    against `expected_behavior`; skipped on rows without it), `plan_words` and `latency_s` (code).
  - `model_experiments.py` holds prompt + dataset fixed and compares models
    (`--models azure:<deployment>,vercel:<gateway id>`); judges always use the configured model.

## Fault injection

`travel/faults.py` breaks parts of a turn on purpose so Arize receives errors, slow spans and bad plans. Each type
has its own switch:

| Type | Where | What happens | Should be caught by |
|---|---|---|---|
| `tool_errors` | every third-party API span (`external_call`), `city_guide_search` | simulated 503 / timeout / 429; the span is ERROR, then the normal fallback runs (or the agent gets an error ToolMessage) | error-rate views, fallback spans |
| `bad_data` | `weather_forecast`, `city_guide_search`, `flight_search`, `hotel_search` (every call) | weather from a decoy city (e.g. 31 °C storms in December Lisbon), the guide entries that match the query worst (RETRIEVER span gets `metadata.fault_injected`), flights a day early, hotels 2.5-4x the budget cap, all labelled live | City Guide RAG Relevance; constraint checks. Groundedness passes (the plan repeats a bad brief) |
| `hallucination` | supervisor (model middleware), enforced | `skip_specialists`: tools removed and prompt replaced, so the plan comes from memory; `invent`: the final plan is rewritten by a second model call with invented places, addresses, prices and hours, changed figures and caveats removed | Plan Groundedness (6/6 ungrounded in testing), `correct_routing` |
| `latency` | model calls and third-party calls | 3-10 s delay | latency views |
| `llm_errors` | one model call per turn | simulated 429 / timeout / 500 on a failed `ChatOpenAI` LLM span; in a specialist the supervisor sees the failure, in the supervisor the turn fails | error-rate views |

- **Switch:** `FAULTS` / `FAULT_RATE` in `.env` (default), the sidebar panel in the web UI (sent per request as
  `faults` in `/api/plan`), or `plan.py --faults ... --fault-rate ...`. `experiments.py` always passes
  `FaultConfig.off()`.
- **Rate:** `FAULT_RATE` is the chance per turn that each enabled type is active. In an active turn
  `bad_data` and `hallucination` fire every time; `tool_errors` and `latency` fire at each injection point
  with probability 0.5 (`POINT_RATES`), so fallbacks still run; `llm_errors` fires at most once.
- **Labels:** the span where a fault fired gets tag `fault-injected`, `fault.injected`, `fault.type`,
  `fault.detail` and a `fault_injected` event. The `travel_plan` span gets `metadata.faults_enabled`,
  `metadata.faults_fired`, `metadata.fault_details`, `metadata.fault_rate`, and the tag if any fault fired.
  The judges don't read these fields. To see which faults the evals caught, filter on the tag.
- The hallucination override is not a supervisor prompt version; `metadata.prompt_version` still shows the
  real one, so nothing extra is synced to Arize.

## Commands

```bash
.venv/bin/python -m travel.rag
```

builds the RAG index (also built automatically on first run). Edit `city_guides.json` and re-run to update it.

```bash
.venv/bin/python plan.py "3 days in Lisbon next week, into food and wellness, mid budget, flying from London"
```

```bash
.venv/bin/python plan.py
```

(interactive chat), or the web UI at http://127.0.0.1:8000 (set `PORT` to change it):

```bash
.venv/bin/python server.py
```

The page shows a departure board of the four specialists: each row flips from standby to running to done as the supervisor calls it, with its elapsed time, and the plan lists the specialists that produced it.

Experiments (supervisor prompt v1 vs v2, uploaded to Arize; `--dry-run` for 3 rows locally):

```bash
.venv/bin/python experiments.py
```

A full plan takes about 10 s on Azure (DeepSeek-V4.1-Flash), or several minutes on the free nemotron fallback.

## Layout

| Path | What |
|------|------|
| `travel/config.py` | env loading, `get_llm()` model factory (Azure AI Foundry or Vercel) |
| `travel/rag.py` | ChromaDB index build + filtered semantic search |
| `travel/tools.py` | `city_guide_search`, `weather_forecast`, `web_search`, `flight_search`, `hotel_search` tools |
| `travel/serpapi.py` | SerpAPI client with quota check and fallback signal |
| `travel/agents.py` | specialist agents, supervisor prompt versions, `stream_plan()` (`travel_plan` span) |
| `travel/tracing.py` | Arize AX tracing setup |
| `travel/faults.py` | fault injection (types, per-turn draw, agent middleware, span labels) |
| `travel/evals.py` | Plan Groundedness judge template + local judge |
| `travel/data/*_requests.json` | experiment dataset sources (core, edge cases, constraints) |
| `model_experiments.py` | model-vs-model experiments in Arize AX |
| `experiments.py` | supervisor prompt experiments in Arize AX |
| `plan.py` | CLI chat |
| `server.py` | web server: page plus NDJSON stream of agent events (`/api/plan`) |
| `web/` | the web UI (HTML, CSS, JS, self-hosted fonts) |

## Known limits

- Search fallback chain (`travel/fallback.py`): SerpAPI (flights/hotels) → Tavily → keyless DuckDuckGo snippets →
  the LLM's own knowledge. It kicks in when a key is missing, a call fails or quota is used up. Each result names its
  source, and the model-knowledge step is flagged UNVERIFIED, so prices and venue names there may be wrong.
- Flight and hotel prices are live only via SerpAPI and point-in-time; nothing is booked. In any fallback they are
  indicative only.
